#pragma once

#include "Base/UnitBase.h"

#include "Common/Conf.h"
#include "CaptureRequest.h"

MAA_CTRL_UNIT_NS_BEGIN

class ScreenCaptureKitScreencap : public ScreencapBase
{
public:
    explicit ScreenCaptureKitScreencap(uint32_t window_id)
        : window_id_(window_id)
    {
    }

    virtual ~ScreenCaptureKitScreencap() override = default;

public: // from ScreencapBase
    virtual std::optional<cv::Mat> screencap() override;

private:
    void screencap_window(uint32_t wid, std::shared_ptr<CaptureRequest<cv::Mat>> request);
    void screencap_display(std::shared_ptr<CaptureRequest<cv::Mat>> request);

    uint32_t window_id_ = 0;
    CaptureRequestGate<cv::Mat> request_gate_;
};

MAA_CTRL_UNIT_NS_END
