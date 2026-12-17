#include "MacOSControlUnitMgr.h"
#include "MacOSRuntimeState.h"

#include "MaaFramework/MaaMsg.h"
#include "MaaUtils/Logger.h"

#include "Input/GlobalEventInput.h"
#include "Input/PostToPidInput.h"
#include "Input/WebCloudControl.h"
#include "Screencap/ScreenCaptureKitScreencap.h"

MAA_CTRL_UNIT_NS_BEGIN

MacOSControlUnitMgr::MacOSControlUnitMgr(uint32_t window_id, MaaMacOSScreencapMethod screencap_method, MaaMacOSInputMethod input_method)
    : window_id_(window_id)
    , screencap_method_(screencap_method)
    , input_method_(input_method)
    , webcloud_enabled_(input_method == kWebCloudInputMethod)
    , cloud_viewport_enabled_(!webcloud_enabled_ && cloud_viewport_requested(window_id))
{
}

bool MacOSControlUnitMgr::connect()
{
    connected_ = false;
    cloud_viewport_.invalidate();

    if (webcloud_enabled_) {
        if (window_id_ != 0) {
            LogError << "Web cloud controller requires window_id 0";
            return false;
        }
        auto webcloud = std::make_shared<WebCloudControl>();
        if (!webcloud->connect()) {
            return false;
        }
        input_ = webcloud;
        screencap_ = webcloud;
        connected_ = true;
        return true;
    }

    switch (screencap_method_) {
    case MaaMacOSScreencapMethod_ScreenCaptureKit:
        // 检查macOS版本
        if (__builtin_available(macOS 14.0, *)) {
            screencap_ = std::make_shared<ScreenCaptureKitScreencap>(window_id_);
        }
        else {
            LogError << "macOS 14.0 or later required for ScreenCaptureKit";
            return false;
        }
        break;
    case MaaMacOSScreencapMethod_None:
        LogWarn << "No screencap method specified, screencap will not work";
        break;
    default:
        LogError << "Unknown screencap method: " << static_cast<int>(screencap_method_);
        break;
    }

    switch (input_method_) {
    case MaaMacOSInputMethod_GlobalEvent:
        input_ = std::make_shared<GlobalEventInput>(window_id_);
        break;
    case MaaMacOSInputMethod_PostToPid:
        input_ = std::make_shared<PostToPidInput>(window_id_);
        break;
    case MaaMacOSInputMethod_None:
        LogWarn << "No input method specified, input will not work";
        break;
    default:
        LogError << "Unknown input method: " << static_cast<int>(input_method_);
        break;
    }

    connected_ = true;
    return true;
}

bool MacOSControlUnitMgr::connected() const
{
    return connected_;
}

bool MacOSControlUnitMgr::request_uuid(std::string& uuid)
{
    uuid = webcloud_enabled_ ? "web-endfield" : std::to_string(window_id_);
    return true;
}

MaaControllerFeature MacOSControlUnitMgr::get_features() const
{
    MaaControllerFeature feat = MaaControllerFeature_None;
    if (input_) {
        feat |= input_->get_features()
                & (MaaControllerFeature_UseMouseDownAndUpInsteadOfClick | MaaControllerFeature_UseKeyboardDownAndUpInsteadOfClick);
    }
    return feat;
}

bool MacOSControlUnitMgr::start_app(const std::string& intent)
{
    (void)intent;
    LogWarn << "start_app not supported on macOS controller";
    return false;
}

bool MacOSControlUnitMgr::stop_app(const std::string& intent)
{
    (void)intent;
    LogWarn << "stop_app not supported on macOS controller";
    return false;
}

bool MacOSControlUnitMgr::screencap(cv::Mat& image)
{
    cloud_viewport_.invalidate();
    if (!screencap_) {
        LogError << "screencap_ is nullptr";
        return false;
    }

    auto opt = screencap_->screencap();
    if (!opt) {
        LogError << "screencap failed";
        return false;
    }

    cloud_viewport_enabled_ = !webcloud_enabled_ && cloud_viewport_requested(window_id_);
    if (cloud_viewport_enabled_) {
        const auto size = cloud_window_size(window_id_);
        const int inset_points = cloud_content_top_points();
        if (!size || inset_points < 0 || size->height <= inset_points) {
            LogError << "Invalid cloud window content geometry";
            return false;
        }
        const int inset_pixels = static_cast<int>(std::lround(static_cast<double>(inset_points) * opt->rows / size->height));
        const cv::Rect content { 0, inset_pixels, opt->cols, opt->rows - inset_pixels };
        if (!cloud_viewport_.prepare(*opt, *size, image, content)) {
            LogError << "Cloud viewport requires landscape content at least 1280 pixels wide and 720 pixels high after uniform scaling"
                     << VAR(opt->cols) << VAR(opt->rows);
            return false;
        }
    }
    else {
        image = std::move(*opt);
    }
    return true;
}

std::optional<cv::Point> MacOSControlUnitMgr::input_point(int x, int y) const
{
    if (!cloud_viewport_enabled_) {
        return cv::Point { x, y };
    }
    const auto size = cloud_window_size(window_id_);
    if (!size) {
        return std::nullopt;
    }
    return cloud_viewport_.to_window(x, y, *size);
}

bool MacOSControlUnitMgr::click(int x, int y)
{
    if (!input_) {
        LogError << "input_ is nullptr";
        return false;
    }

    const auto point = input_point(x, y);
    return point && input_->click(point->x, point->y);
}

bool MacOSControlUnitMgr::swipe(int x1, int y1, int x2, int y2, int duration)
{
    if (!input_) {
        LogError << "input_ is nullptr";
        return false;
    }

    const auto begin = input_point(x1, y1);
    const auto end = input_point(x2, y2);
    return begin && end && input_->swipe(begin->x, begin->y, end->x, end->y, duration);
}

bool MacOSControlUnitMgr::touch_down(int contact, int x, int y, int pressure)
{
    if (!input_) {
        LogError << "input_ is nullptr";
        return false;
    }

    const auto point = input_point(x, y);
    return point && input_->touch_down(contact, point->x, point->y, pressure);
}

bool MacOSControlUnitMgr::touch_move(int contact, int x, int y, int pressure)
{
    if (!input_) {
        LogError << "input_ is nullptr";
        return false;
    }

    const auto point = input_point(x, y);
    return point && input_->touch_move(contact, point->x, point->y, pressure);
}

bool MacOSControlUnitMgr::touch_up(int contact)
{
    if (!input_) {
        LogError << "input_ is nullptr";
        return false;
    }

    return input_->touch_up(contact);
}

bool MacOSControlUnitMgr::relative_move(int dx, int dy)
{
    return input_ && input_->relative_move(dx, dy);
}

bool MacOSControlUnitMgr::click_key(int key)
{
    if (!input_) {
        LogError << "input_ is nullptr";
        return false;
    }

    return input_->click_key(key);
}

bool MacOSControlUnitMgr::input_text(const std::string& text)
{
    if (!input_) {
        LogError << "input_ is nullptr";
        return false;
    }

    return input_->input_text(text);
}

bool MacOSControlUnitMgr::key_down(int key)
{
    if (!input_) {
        LogError << "input_ is nullptr";
        return false;
    }

    return input_->key_down(key);
}

bool MacOSControlUnitMgr::key_up(int key)
{
    if (!input_) {
        LogError << "input_ is nullptr";
        return false;
    }

    return input_->key_up(key);
}

bool MacOSControlUnitMgr::scroll(int dx, int dy)
{
    if (!input_) {
        LogError << "input_ is nullptr";
        return false;
    }

    return input_->scroll(dx, dy);
}

bool MacOSControlUnitMgr::inactive()
{
    if (webcloud_enabled_ && input_) {
        return std::static_pointer_cast<WebCloudControl>(input_)->inactive();
    }
    return true;
}

json::object MacOSControlUnitMgr::get_info() const
{
    json::object info;
    info["type"] = "macos";
    info["window_id"] = window_id_;
    info["screencap_method"] = static_cast<int64_t>(screencap_method_);
    info["input_method"] = static_cast<int64_t>(input_method_);
    if (webcloud_enabled_) {
        info["webcloud"] = true;
        info["cloud_viewport_experimental"] = false;
        return info;
    }
    info["input_state"] = macos_runtime_state(window_id_);
    info["cloud_viewport_experimental"] = cloud_viewport_enabled_;
    if (cloud_viewport_enabled_) {
        info["cloud_viewport_mode"] = "native-width1280";
        info["cloud_content_top_points"] = cloud_content_top_points();
    }
    return info;
}

MAA_CTRL_UNIT_NS_END
