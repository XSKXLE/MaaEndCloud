package retention

import (
	"fmt"
	"os"
	"path/filepath"
	"testing"
	"time"
)

func diagnostic(t *testing.T, dir, name string, size int64, modified time.Time) string {
	t.Helper()
	if err := os.MkdirAll(dir, 0755); err != nil {
		t.Fatal(err)
	}
	path := filepath.Join(dir, name)
	file, err := os.Create(path)
	if err != nil {
		t.Fatal(err)
	}
	if err := file.Truncate(size); err != nil {
		t.Fatal(err)
	}
	if err := file.Close(); err != nil {
		t.Fatal(err)
	}
	if err := os.Chtimes(path, modified, modified); err != nil {
		t.Fatal(err)
	}
	return path
}

func assertExists(t *testing.T, path string, want bool) {
	t.Helper()
	_, err := os.Lstat(path)
	if (err == nil) != want {
		t.Fatalf("exists(%s) = %v, want %v", path, err == nil, want)
	}
}

func TestCleanupBudgetsAndProtectedFiles(t *testing.T) {
	dir := t.TempDir()
	now := time.Now()
	for i := 0; i < 5; i++ {
		diagnostic(t, dir, fmt.Sprintf("maafw.bak.2026.10.29-00.00.0%d.1.log", i), 10,
			now.Add(-time.Duration(20+i)*time.Minute))
	}
	fresh := diagnostic(t, dir, "maafw.bak.2026.10.29-01.00.00.1.log", 10, now)
	for i := 0; i < 22; i++ {
		diagnostic(t, filepath.Join(dir, "on_error"), fmt.Sprintf("2026.10.29-00.00.%02d.1_Node.png", i), 10,
			now.Add(-time.Duration(20+i)*time.Minute))
	}
	freshImage := diagnostic(t, filepath.Join(dir, "on_error"), "2026.10.29-01.00.00.1_Node.png", 10, now)
	protected := []string{
		diagnostic(t, dir, "maafw.log", 100, now.Add(-time.Hour)),
		diagnostic(t, dir, "go-service.log", 100, now.Add(-time.Hour)),
		diagnostic(t, dir, "maafw.bak.notes.log", 100, now.Add(-time.Hour)),
		diagnostic(t, filepath.Join(dir, "record"), "IMS.json", 100, now.Add(-time.Hour)),
		diagnostic(t, filepath.Join(dir, "on_error"), "user-image.png", 100, now.Add(-time.Hour)),
	}
	removed, bytes, err := cleanDebugDir(dir, now)
	if err != nil || removed != 7 || bytes != 70 {
		t.Fatalf("cleanup = (%d, %d, %v), want (7, 70, nil)", removed, bytes, err)
	}
	assertExists(t, fresh, true)
	assertExists(t, freshImage, true)
	assertExists(t, filepath.Join(dir, "maafw.bak.2026.10.29-00.00.00.1.log"), true)
	assertExists(t, filepath.Join(dir, "maafw.bak.2026.10.29-00.00.01.1.log"), false)
	for _, path := range protected {
		assertExists(t, path, true)
	}
	removed, bytes, err = cleanDebugDir(dir, now)
	if err != nil || removed != 0 || bytes != 0 {
		t.Fatalf("second cleanup = (%d, %d, %v), want no changes", removed, bytes, err)
	}
}

func TestCleanupByteBudget(t *testing.T) {
	dir := t.TempDir()
	now := time.Now()
	const mib = 1 << 20
	first := diagnostic(t, dir, "maafw.bak.2026.10.29-00.00.00.1.log", 40*mib, now.Add(-20*time.Minute))
	tooLarge := diagnostic(t, dir, "maafw.bak.2026.10.29-00.00.01.1.log", 35*mib, now.Add(-21*time.Minute))
	third := diagnostic(t, dir, "maafw.bak.2026.10.29-00.00.02.1.log", 20*mib, now.Add(-22*time.Minute))
	for i := 0; i < 14; i++ {
		diagnostic(t, filepath.Join(dir, "on_error"), fmt.Sprintf("2026.10.29-00.00.%02d.1_Node.png", i), 5*mib,
			now.Add(-time.Duration(20+i)*time.Minute))
	}
	removed, bytes, err := cleanDebugDir(dir, now)
	if err != nil || removed != 3 || bytes != 45*mib {
		t.Fatalf("cleanup = (%d, %d, %v), want (3, 45 MiB, nil)", removed, bytes, err)
	}
	assertExists(t, first, true)
	assertExists(t, tooLarge, false)
	assertExists(t, third, true)
}

func TestFreshDiagnosticsAreNotRemovedWhenOverBudget(t *testing.T) {
	dir := t.TempDir()
	now := time.Now()
	for i := 0; i < 3; i++ {
		diagnostic(t, dir, fmt.Sprintf("maafw.bak.2026.10.29-00.00.0%d.1.log", i), 30<<20, now.Add(-time.Duration(i)*time.Minute))
	}
	old := diagnostic(t, dir, "maafw.bak.2026.10.28-00.00.00.1.log", 1, now.Add(-time.Hour))
	removed, _, err := cleanDebugDir(dir, now)
	if err != nil || removed != 1 {
		t.Fatalf("cleanup = (%d, %v), want only the old file removed", removed, err)
	}
	assertExists(t, old, false)
	for i := 0; i < 3; i++ {
		assertExists(t, filepath.Join(dir, fmt.Sprintf("maafw.bak.2026.10.29-00.00.0%d.1.log", i)), true)
	}
}

func TestCleanupDoesNotFollowLinks(t *testing.T) {
	dir, outside := t.TempDir(), t.TempDir()
	now := time.Now()
	target := diagnostic(t, outside, "2026.10.29-00.00.00.1_Node.png", 70<<20, now.Add(-time.Hour))
	if err := os.Symlink(outside, filepath.Join(dir, "on_error")); err != nil {
		t.Fatal(err)
	}
	if err := os.Symlink(target, filepath.Join(dir, "maafw.bak.2026.10.29-00.00.00.1.log")); err != nil {
		t.Fatal(err)
	}
	removed, _, err := cleanDebugDir(dir, now)
	if err != nil || removed != 0 {
		t.Fatalf("cleanup = (%d, %v), want links untouched", removed, err)
	}
	assertExists(t, target, true)
}

func TestDebugDirsRecognizesAppAndRejectsEscapingOutputLink(t *testing.T) {
	root := t.TempDir()
	startup := filepath.Join(root, "MaaEndCloud.app", "Contents", "MacOS")
	debug := filepath.Join(root, "MaaEndCloud.app", "Contents", "Resources", "runtime", "debug")
	home := filepath.Join(root, "home")
	hostDebug := filepath.Join(home, "Library", "Application Support", "MXU", "debug")
	for _, path := range []string{startup, filepath.Join(debug, "cpp-algo", "debug"), hostDebug} {
		if err := os.MkdirAll(path, 0755); err != nil {
			t.Fatal(err)
		}
	}
	diagnostic(t, startup, "MaaEnd", 1, time.Now())
	if err := os.Symlink(debug, filepath.Join(startup, "debug")); err != nil {
		t.Fatal(err)
	}
	if dirs := debugDirs(startup, home, "darwin", ""); len(dirs) != 3 {
		t.Fatalf("app with empty PI client has %d roots, want runtime, cpp and MXU", len(dirs))
	}
	standalone := filepath.Join(root, "standalone")
	if err := os.Mkdir(standalone, 0755); err != nil {
		t.Fatal(err)
	}
	if err := os.Symlink(hostDebug, filepath.Join(standalone, "debug")); err != nil {
		t.Fatal(err)
	}
	if dirs := debugDirs(standalone, home, "darwin", ""); len(dirs) != 0 {
		t.Fatalf("unrelated output link enabled roots: %v", dirs)
	}
}
