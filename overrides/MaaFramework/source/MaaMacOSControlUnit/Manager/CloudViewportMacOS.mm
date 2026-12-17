#include "CloudViewport.h"

#include <cstdlib>
#include <charconv>
#include <string_view>

#include <AppKit/AppKit.h>

#include "Input/InputUtils.h"
#include "MaaUtils/Logger.h"

MAA_CTRL_UNIT_NS_BEGIN

std::optional<cv::Size> cloud_window_size(uint32_t window_id)
{
    WindowInfo info;
    if (!get_window_info(window_id, info) || info.pid <= 0 || info.bounds.size.width <= 0 || info.bounds.size.height <= 0) {
        return std::nullopt;
    }

    @autoreleasepool {
        NSRunningApplication* app = [NSRunningApplication runningApplicationWithProcessIdentifier:info.pid];
        if (!app || ![app.bundleIdentifier isEqualToString:@"com.hypergryph.cloud.endfield"]) {
            const char* bundle = app ? app.bundleIdentifier.UTF8String : nullptr;
            LogDebug << "Cloud window identity unavailable or different" << VAR(window_id) << VAR(info.pid)
                     << (bundle ? bundle : "(no bundle identifier)");
            return std::nullopt;
        }
    }

    return cv::Size { static_cast<int>(info.bounds.size.width), static_cast<int>(info.bounds.size.height) };
}

bool cloud_viewport_requested(uint32_t window_id)
{
    const char* setting = std::getenv("MAA_MACOS_CLOUD_VIEWPORT");
    // This development controller identifies the actual cloud-game window.
    // LaunchServices does not consistently propagate LSEnvironment on reopen.
    return (!setting || std::string_view(setting) == "native-width1280") && cloud_window_size(window_id).has_value();
}

int cloud_content_top_points()
{
    const char* setting = std::getenv("MAA_MACOS_CLOUD_CONTENT_TOP");
    if (!setting) {
        return 32;
    }
    const std::string_view value(setting);
    int points = 0;
    const auto [end, error] = std::from_chars(value.data(), value.data() + value.size(), points);
    return error == std::errc() && end == value.data() + value.size() && points >= 0 && points <= 64 ? points : -1;
}

MAA_CTRL_UNIT_NS_END
