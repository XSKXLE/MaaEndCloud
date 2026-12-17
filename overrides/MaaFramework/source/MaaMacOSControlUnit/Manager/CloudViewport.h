#pragma once

#include <algorithm>
#include <cmath>
#include <cstdint>
#include <optional>

#include <opencv2/core.hpp>
#include <opencv2/imgproc.hpp>

#include "Common/Conf.h"

MAA_CTRL_UNIT_NS_BEGIN

// Preserve template geometry. Task resources still need native-aspect ROI validation.
class CloudViewport
{
public:
    static constexpr int width = 1280;
    static constexpr int minimum_height = 720;

    bool prepare(const cv::Mat& source, cv::Size window_size, cv::Mat& output, cv::Rect content = {})
    {
        invalidate();
        output.release();
        if (source.empty() || window_size.empty()) {
            return false;
        }
        if (content == cv::Rect()) {
            content = { 0, 0, source.cols, source.rows };
        }
        const cv::Rect bounds(0, 0, source.cols, source.rows);
        if (content.width < width || content.height < minimum_height || content.width <= content.height
            || (content & bounds) != content) {
            return false;
        }
        const int height = static_cast<int>(std::lround(static_cast<double>(content.height) * width / content.width));
        if (height < minimum_height) {
            return false;
        }
        cv::resize(source(content), output, { width, height }, 0, 0, cv::INTER_LINEAR);
        capture_size_ = source.size();
        window_size_ = window_size;
        content_ = content;
        canvas_size_ = output.size();
        return !output.empty();
    }

    std::optional<cv::Point> to_window(int x, int y, cv::Size current_window_size) const
    {
        if (capture_size_.empty() || current_window_size != window_size_ || x < 0 || y < 0 || x >= canvas_size_.width
            || y >= canvas_size_.height) {
            return std::nullopt;
        }

        // Match OpenCV's pixel-center convention, including the half-pixel offset.
        const auto map_axis = [](int value, int offset, int content_extent, int capture_extent, int window_extent, int target_extent) {
            const double pixel = offset + (static_cast<double>(value) + 0.5) * content_extent / target_extent - 0.5;
            const double point = pixel * window_extent / capture_extent;
            return std::clamp(static_cast<int>(std::lround(point)), 0, window_extent - 1);
        };
        return cv::Point { map_axis(x, content_.x, content_.width, capture_size_.width, window_size_.width, canvas_size_.width),
                           map_axis(y, content_.y, content_.height, capture_size_.height, window_size_.height, canvas_size_.height) };
    }

    void invalidate()
    {
        capture_size_ = {};
        window_size_ = {};
        content_ = {};
        canvas_size_ = {};
    }

private:
    cv::Size capture_size_;
    cv::Size window_size_;
    cv::Rect content_;
    cv::Size canvas_size_;
};

bool cloud_viewport_requested(uint32_t window_id);
std::optional<cv::Size> cloud_window_size(uint32_t window_id);
int cloud_content_top_points();

MAA_CTRL_UNIT_NS_END
