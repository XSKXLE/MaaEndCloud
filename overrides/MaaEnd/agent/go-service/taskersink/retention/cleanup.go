package retention

import (
	"errors"
	"io/fs"
	"os"
	"path/filepath"
	"regexp"
	"sort"
	"strings"
	"time"
)

const maxDiagnosticBytes int64 = 64 << 20

var (
	backupName = regexp.MustCompile(`^maafw\.bak\.\d{4}\.\d{2}\.\d{2}-\d{2}\.\d{2}\.\d{2}\.\d{1,3}\.log$`)
	errorImage = regexp.MustCompile(`^\d{4}\.\d{2}\.\d{2}-\d{2}\.\d{2}\.\d{2}\.\d{1,3}_.+\.png$`)
)

// debugDirs follows only the known output-root links, never links inside diagnostic folders.
func debugDirs(startup, home, platform, client string) []string {
	scope := startup
	macOSApp := filepath.Base(startup) == "MacOS" && filepath.Base(filepath.Dir(startup)) == "Contents" &&
		strings.HasSuffix(filepath.Dir(filepath.Dir(startup)), ".app")
	if macOSApp {
		scope = filepath.Dir(startup)
	}
	candidates := [][2]string{
		{filepath.Join(startup, "debug"), scope},
		{filepath.Join(startup, "debug", "cpp-algo", "debug"), scope},
	}
	main, err := os.Lstat(filepath.Join(startup, "MaaEnd"))
	maaApp := macOSApp && err == nil && main.Mode().IsRegular()
	if platform == "darwin" && home != "" && (client == "MXU" || maaApp) {
		// Same data-directory rule as MXU commands/utils.rs get_app_data_dir().
		data := filepath.Join(home, "Library", "Application Support", "MXU")
		candidates = append(candidates, [2]string{filepath.Join(data, "debug"), data})
	}

	var dirs []string
	seen := map[string]bool{}
	for _, candidate := range candidates {
		dir, err := filepath.EvalSymlinks(candidate[0])
		if err != nil {
			continue
		}
		base, err := filepath.EvalSymlinks(candidate[1])
		if err != nil {
			continue
		}
		rel, err := filepath.Rel(base, dir)
		if err != nil || rel == ".." || strings.HasPrefix(rel, ".."+string(filepath.Separator)) || filepath.IsAbs(rel) || seen[dir] {
			continue
		}
		seen[dir] = true
		dirs = append(dirs, dir)
	}
	return dirs
}

func cleanDebugDir(dir string, now time.Time) (int, int64, error) {
	logs, logBytes, logErr := pruneFiles(dir, backupName, 2, maxDiagnosticBytes, now)
	images, imageBytes, imageErr := pruneFiles(filepath.Join(dir, "on_error"), errorImage, 20, maxDiagnosticBytes, now)
	return logs + images, logBytes + imageBytes, errors.Join(logErr, imageErr)
}

type diagnosticFile struct {
	path string
	info fs.FileInfo
}

func pruneFiles(dir string, pattern *regexp.Regexp, maxFiles int, maxBytes int64, now time.Time) (int, int64, error) {
	dirInfo, err := os.Lstat(dir)
	if errors.Is(err, os.ErrNotExist) {
		return 0, 0, nil
	}
	if err != nil {
		return 0, 0, err
	}
	if !dirInfo.IsDir() {
		return 0, 0, nil
	}
	entries, err := os.ReadDir(dir)
	if err != nil {
		return 0, 0, err
	}
	var files []diagnosticFile
	for _, entry := range entries {
		if !pattern.MatchString(entry.Name()) {
			continue
		}
		info, err := entry.Info()
		if err != nil || !info.Mode().IsRegular() {
			continue
		}
		files = append(files, diagnosticFile{filepath.Join(dir, entry.Name()), info})
	}
	sort.Slice(files, func(i, j int) bool {
		if files[i].info.ModTime().Equal(files[j].info.ModTime()) {
			return files[i].path > files[j].path
		}
		return files[i].info.ModTime().After(files[j].info.ModTime())
	})

	cutoff := now.Add(-10 * time.Minute)
	kept, removed := 0, 0
	var keptBytes, removedBytes int64
	var removeErr error
	for _, file := range files {
		size := file.info.Size()
		// Fresh diagnostics can still be written. They count toward both budgets,
		// but are retained even when they temporarily exceed those budgets.
		if !file.info.ModTime().Before(cutoff) || (kept < maxFiles && keptBytes+size <= maxBytes) {
			kept++
			keptBytes += size
			continue
		}
		current, err := os.Lstat(file.path)
		if errors.Is(err, os.ErrNotExist) {
			continue
		}
		if err != nil {
			removeErr = errors.Join(removeErr, err)
			continue
		}
		if !current.Mode().IsRegular() || !os.SameFile(file.info, current) ||
			current.Size() != size || !current.ModTime().Equal(file.info.ModTime()) {
			continue
		}
		if err := os.Remove(file.path); err != nil {
			if !errors.Is(err, os.ErrNotExist) {
				removeErr = errors.Join(removeErr, err)
			}
			continue
		}
		removed++
		removedBytes += size
	}
	return removed, removedBytes, removeErr
}
