// Package retention bounds temporary MaaFramework diagnostics without touching live logs or records.
package retention

import (
	"os"
	"runtime"
	"sync"
	"time"

	"github.com/MaaXYZ/MaaEnd/agent/go-service/pkg/fsutil"
	"github.com/MaaXYZ/MaaEnd/agent/go-service/pkg/pienv"
	maa "github.com/MaaXYZ/maa-framework-go/v4"
	"github.com/rs/zerolog/log"
)

var _ maa.TaskerEventSink = &sink{}

type sink struct {
	mu      sync.Mutex
	lastRun time.Time
}

// Register cleans stale diagnostics at agent startup and after task completion.
func Register() {
	s := &sink{}
	s.clean()
	maa.AgentServerAddTaskerSink(s)
}

func (s *sink) OnTaskerTask(_ *maa.Tasker, event maa.EventStatus, _ maa.TaskerTaskDetail) {
	if event == maa.EventStatusSucceeded || event == maa.EventStatusFailed {
		s.clean()
	}
}

func (s *sink) clean() {
	s.mu.Lock()
	defer s.mu.Unlock()

	now := time.Now()
	// Nested task callbacks can arrive in quick succession; file retention is not frame work.
	if now.Sub(s.lastRun) < time.Minute {
		return
	}
	s.lastRun = now
	startup, err := fsutil.StartupDir()
	if err != nil {
		log.Warn().Err(err).Str("component", "retention").Msg("Cannot resolve diagnostic output directory")
		return
	}
	home, _ := os.UserHomeDir()
	for _, dir := range debugDirs(startup, home, runtime.GOOS, pienv.ClientName()) {
		removed, bytes, err := cleanDebugDir(dir, now)
		if err != nil {
			log.Warn().Err(err).Str("component", "retention").Str("directory", dir).
				Msg("Could not remove some stale diagnostics")
		}
		if removed > 0 {
			log.Info().Str("component", "retention").Str("directory", dir).
				Int("removed_files", removed).Int64("removed_bytes", bytes).
				Msg("Removed stale diagnostics")
		}
	}
}
