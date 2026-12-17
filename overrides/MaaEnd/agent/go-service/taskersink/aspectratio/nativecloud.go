package aspectratio

import (
	"encoding/json"
	"fmt"

	"github.com/MaaXYZ/maa-framework-go/v4"
	"github.com/rs/zerolog/log"
)

func isNativeCloudController(info string) bool {
	var profile struct {
		Type string `json:"type"`
		Mode string `json:"cloud_viewport_mode"`
	}
	return json.Unmarshal([]byte(info), &profile) == nil && profile.Type == "macos" && profile.Mode == "native-width1280"
}

func nativeCloudResolutionOK(width, height int32) bool {
	return width == targetWidth && height >= targetHeight && height < width
}

func prepareNativeCloudController(controller *maa.Controller) (bool, error) {
	info, err := controller.GetInfo()
	log.Debug().Err(err).Str("controller_info", info).Msg("Native cloud controller profile returned by active runtime")
	if err != nil || !isNativeCloudController(info) {
		return false, nil
	}
	// The Mac unit already scales uniformly to width 1280. Resizing its short
	// side back to 720 would shrink templates on taller cloud-client windows.
	if err := controller.SetScreenshot(maa.WithScreenshotTargetLongSide(targetWidth)); err != nil {
		return true, fmt.Errorf("configure native cloud screenshot: %w", err)
	}
	return true, nil
}
