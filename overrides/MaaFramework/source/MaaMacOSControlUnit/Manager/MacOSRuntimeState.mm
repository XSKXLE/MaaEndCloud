#include "MacOSRuntimeState.h"

#include <AppKit/AppKit.h>
#include <ApplicationServices/ApplicationServices.h>

#include "Input/InputUtils.h"

MAA_CTRL_UNIT_NS_BEGIN

json::object macos_runtime_state(uint32_t window_id)
{
    @autoreleasepool {
        json::object state;
        state["accessibility_trusted"] = static_cast<bool>(AXIsProcessTrusted());
        state["event_post_allowed"] = static_cast<bool>(CGPreflightPostEventAccess());
        state["screen_capture_allowed"] = static_cast<bool>(CGPreflightScreenCaptureAccess());
        state["sender_pid"] = static_cast<int64_t>(NSProcessInfo.processInfo.processIdentifier);
        NSRunningApplication* front = NSWorkspace.sharedWorkspace.frontmostApplication;
        state["frontmost_pid"] = static_cast<int64_t>(front ? front.processIdentifier : -1);
        state["frontmost_bundle"] = front.bundleIdentifier ? front.bundleIdentifier.UTF8String : "";
        WindowInfo window;
        if (get_window_info(window_id, window)) {
            NSRunningApplication* target = [NSRunningApplication runningApplicationWithProcessIdentifier:window.pid];
            state["target_pid"] = static_cast<int64_t>(window.pid);
            state["target_bundle"] = target.bundleIdentifier ? target.bundleIdentifier.UTF8String : "";
            state["target_is_frontmost"] = front && front.processIdentifier == window.pid;
        }
        return state;
    }
}

MAA_CTRL_UNIT_NS_END
