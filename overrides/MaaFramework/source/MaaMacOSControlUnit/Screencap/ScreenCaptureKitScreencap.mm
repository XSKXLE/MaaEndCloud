#include "ScreenCaptureKitScreencap.h"

#include "MaaUtils/Logger.h"
#include "Manager/CloudViewport.h"
#include <opencv2/core.hpp>
#include <opencv2/imgproc.hpp>

#include <ApplicationServices/ApplicationServices.h>
#include <CoreFoundation/CoreFoundation.h>
#include <CoreMedia/CoreMedia.h>
#include <CoreVideo/CoreVideo.h>
#include <ScreenCaptureKit/ScreenCaptureKit.h>

MAA_CTRL_UNIT_NS_BEGIN

// 将 CMSampleBuffer 中的 BGRA 像素缓冲区转换为 BGR cv::Mat
cv::Mat image_from_sample_buffer(CMSampleBufferRef sample_buffer)
{
    CVImageBufferRef pixel_buffer = CMSampleBufferGetImageBuffer(sample_buffer);
    if (!pixel_buffer) {
        return {};
    }

    CVPixelBufferLockBaseAddress(pixel_buffer, kCVPixelBufferLock_ReadOnly);

    void* base = CVPixelBufferGetBaseAddress(pixel_buffer);
    int width = static_cast<int>(CVPixelBufferGetWidth(pixel_buffer));
    int height = static_cast<int>(CVPixelBufferGetHeight(pixel_buffer));
    size_t bytes_per_row = CVPixelBufferGetBytesPerRow(pixel_buffer);

    cv::Mat result;
    if (base && width > 0 && height > 0) {
        cv::Mat raw_image(height, width, CV_8UC4, base, bytes_per_row);
        cv::cvtColor(raw_image, result, cv::COLOR_BGRA2BGR);
    }

    CVPixelBufferUnlockBaseAddress(pixel_buffer, kCVPixelBufferLock_ReadOnly);
    return result;
}

std::optional<cv::Mat> ScreenCaptureKitScreencap::screencap()
{
    // Automatic previews must never initiate authorization dialogs.
    if (!CGPreflightScreenCaptureAccess()) {
        LogError << "Screen recording permission missing; authorize this build before capturing";
        return std::nullopt;
    }
    auto [request, submit] = request_gate_.join_or_begin();
    if (submit) {
        if (window_id_ != 0) {
            screencap_window(window_id_, request);
        }
        else {
            screencap_display(request);
        }
    }
    else {
        LogDebug << "Waiting for the existing ScreenCaptureKit request";
    }
    return request->wait_fresh_for(std::chrono::seconds(5));
}

void ScreenCaptureKitScreencap::screencap_window(uint32_t wid, std::shared_ptr<CaptureRequest<cv::Mat>> request)
{
    LogDebug << "Requesting shareable window content" << VAR(wid);
    [SCShareableContent getShareableContentWithCompletionHandler:^(SCShareableContent* content, NSError* error) {
        LogDebug << "Shareable window content callback" << VAR(wid);
        if (error || !content) {
            LogError << "Failed to get shareable content";
            request->complete(std::nullopt);
            return;
        }

        SCWindow* target_window = nil;
        for (SCWindow* window in content.windows) {
            if (window.windowID == wid) {
                target_window = window;
                break;
            }
        }

        if (!target_window) {
            LogError << "Target window not found";
            request->complete(std::nullopt);
            return;
        }

        SCContentFilter* filter = [[SCContentFilter alloc] initWithDesktopIndependentWindow:target_window];
        if (!filter) {
            LogError << "Failed to create content filter";
            request->complete(std::nullopt);
            return;
        }

        SCStreamConfiguration* config = [[SCStreamConfiguration alloc] init];
        config.width = target_window.frame.size.width;
        config.height = target_window.frame.size.height;
        if (cloud_viewport_requested(wid)) {
            const double scale = filter.pointPixelScale;
            if (!std::isfinite(scale) || scale <= 0) {
                LogError << "Invalid ScreenCaptureKit pixel scale";
                [filter release];
                [config release];
                request->complete(std::nullopt);
                return;
            }
            config.ignoreShadowsSingleWindow = YES;
            config.width = static_cast<size_t>(std::ceil(target_window.frame.size.width * scale));
            config.height = static_cast<size_t>(std::ceil(target_window.frame.size.height * scale));
        }
        config.pixelFormat = kCVPixelFormatType_32BGRA;
        config.colorSpaceName = kCGColorSpaceSRGB;
        config.showsCursor = NO;

        if (@available(macOS 14.0, *)) {
            LogDebug << "Submitting window screenshot" << VAR(wid);
            [SCScreenshotManager
                captureSampleBufferWithFilter:filter
                                configuration:config
                            completionHandler:^(CMSampleBufferRef sampleBuffer, NSError* err) {
                                LogDebug << "Window screenshot callback" << VAR(wid) << VAR(err != nil);
                                if (!err && sampleBuffer) {
                                    cv::Mat image = image_from_sample_buffer(sampleBuffer);
                                    [filter release];
                                    [config release];
                                    request->complete(image.empty() ? std::nullopt : std::optional<cv::Mat>(std::move(image)));
                                    return;
                                }
                                else {
                                    LogError << "Screenshot failed";
                                }
                                [filter release];
                                [config release];
                                request->complete(std::nullopt);
                            }];
        }
        else {
            [filter release];
            [config release];
            request->complete(std::nullopt);
        }
    }];

}

void ScreenCaptureKitScreencap::screencap_display(std::shared_ptr<CaptureRequest<cv::Mat>> request)
{
    [SCShareableContent getShareableContentWithCompletionHandler:^(SCShareableContent* content, NSError* error) {
        if (error || !content || content.displays.count == 0) {
            LogError << "Failed to get shareable content or no display found";
            request->complete(std::nullopt);
            return;
        }

        SCDisplay* display = content.displays[0];
        SCContentFilter* filter = [[SCContentFilter alloc] initWithDisplay:display excludingWindows:@[]];
        SCStreamConfiguration* config = [[SCStreamConfiguration alloc] init];
        config.width = display.width;
        config.height = display.height;
        config.pixelFormat = kCVPixelFormatType_32BGRA;
        config.colorSpaceName = kCGColorSpaceSRGB;
        config.showsCursor = NO;

        if (@available(macOS 14.0, *)) {
            [SCScreenshotManager
                captureSampleBufferWithFilter:filter
                                configuration:config
                            completionHandler:^(CMSampleBufferRef sampleBuffer, NSError* err) {
                                if (!err && sampleBuffer) {
                                    cv::Mat image = image_from_sample_buffer(sampleBuffer);
                                    [filter release];
                                    [config release];
                                    request->complete(image.empty() ? std::nullopt : std::optional<cv::Mat>(std::move(image)));
                                    return;
                                }
                                else {
                                    LogError << "Screenshot failed";
                                }
                                [filter release];
                                [config release];
                                request->complete(std::nullopt);
                            }];
        }
        else {
            [filter release];
            [config release];
            request->complete(std::nullopt);
        }
    }];

}

MAA_CTRL_UNIT_NS_END
