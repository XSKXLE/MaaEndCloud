package aspectratio

import "testing"

func TestNativeCloudControllerRequiresMatchingUnitProfile(t *testing.T) {
	for _, test := range []struct {
		name string
		info string
		want bool
	}{
		{"native", `{"type":"macos","cloud_viewport_mode":"native-width1280"}`, true},
		{"stock mac", `{"type":"macos"}`, false},
		{"old warp prototype", `{"type":"macos","cloud_viewport_experimental":true}`, false},
		{"adb", `{"type":"adb","cloud_viewport_mode":"native-width1280"}`, false},
		{"invalid", `not json`, false},
	} {
		t.Run(test.name, func(t *testing.T) {
			if got := isNativeCloudController(test.info); got != test.want {
				t.Fatalf("got %v, want %v", got, test.want)
			}
		})
	}
}

func TestNativeCloudResolution(t *testing.T) {
	for _, test := range []struct {
		width, height int32
		want          bool
	}{
		{1280, 720, true}, {1280, 776, true}, {1280, 804, true},
		{1097, 720, false}, {1280, 719, false}, {1280, 1280, false}, {0, 0, false},
	} {
		if got := nativeCloudResolutionOK(test.width, test.height); got != test.want {
			t.Errorf("%dx%d: got %v, want %v", test.width, test.height, got, test.want)
		}
	}
}
