#include <cmath>
#include <iostream>
#include <stdexcept>

#include "Manager/CloudViewport.h"

using MaaNS::CtrlUnitNs::CloudViewport;

static void require(bool passed, const char* message)
{
    if (!passed) {
        throw std::runtime_error(message);
    }
}

static void check_frame(cv::Size capture_size, cv::Size window_size, cv::Rect content = {})
{
    cv::Mat source(capture_size, CV_32FC2);
    for (int y = 0; y < source.rows; ++y) {
        for (int x = 0; x < source.cols; ++x) {
            source.at<cv::Vec2f>(y, x) = { static_cast<float>(x), static_cast<float>(y) };
        }
    }

    CloudViewport viewport;
    cv::Mat output;
    require(viewport.prepare(source, window_size, output, content), "valid capture rejected");
    if (content == cv::Rect()) {
        content = { 0, 0, source.cols, source.rows };
    }
    const int expected_height = std::lround(1280.0 * content.height / content.width);
    require(output.size() == cv::Size(1280, expected_height), "incorrect recognition canvas");
    const double x_scale = static_cast<double>(content.width) / output.cols;
    const double y_scale = static_cast<double>(content.height) / output.rows;
    require(std::abs(x_scale / y_scale - 1.0) < 0.001, "image aspect ratio was distorted");

    for (int y : { 0, 1, 97, output.rows / 2, output.rows - 2, output.rows - 1 }) {
        for (int x : { 0, 1, 113, 639, 1278, 1279 }) {
            const auto point = viewport.to_window(x, y, window_size);
            require(point.has_value(), "valid input rejected");
            const auto image_point = output.at<cv::Vec2f>(y, x);
            const double expected_x = image_point[0] * window_size.width / capture_size.width;
            const double expected_y = image_point[1] * window_size.height / capture_size.height;
            require(std::abs(point->x - expected_x) <= 0.501, "image/input x mismatch");
            require(std::abs(point->y - expected_y) <= 0.501, "image/input y mismatch");
            require(point->x >= 0 && point->x < window_size.width, "x outside window");
            require(point->y >= 0 && point->y < window_size.height, "y outside window");
        }
    }

    require(!viewport.to_window(20, 20, { window_size.width + 1, window_size.height }), "stale geometry accepted");
    require(!viewport.to_window(-1, 0, window_size), "negative coordinate accepted");
    require(!viewport.to_window(1280, 0, window_size), "right edge outside canvas accepted");
    require(!viewport.to_window(0, output.rows, window_size), "bottom edge outside canvas accepted");
    viewport.invalidate();
    require(!viewport.to_window(0, 0, window_size), "input accepted without current image");
    std::cout << "PASS " << capture_size.width << "x" << capture_size.height << " pixels -> " << window_size.width << "x"
              << window_size.height << " points\n";
}

int main()
{
    check_frame({ 1280, 720 }, { 1280, 720 });
    check_frame({ 1470, 923 }, { 1470, 923 });
    check_frame({ 2940, 1846 }, { 1470, 923 });
    check_frame({ 2262, 1484 }, { 1131, 742 });
    check_frame({ 2560, 1600 }, { 1280, 800 });
    check_frame({ 2262, 1484 }, { 1131, 742 }, { 0, 64, 2262, 1420 });

    CloudViewport viewport;
    cv::Mat result;
    for (const auto size : { cv::Size(0, 0), cv::Size(1131, 742), cv::Size(720, 1280), cv::Size(1280, 719) }) {
        const cv::Mat source = size.empty() ? cv::Mat() : cv::Mat(size, CV_8UC3, cv::Scalar(0));
        require(!viewport.prepare(source, size, result), "invalid/undersized frame accepted");
        require(result.empty(), "invalid frame left a stale image");
    }
    cv::Mat valid(cv::Size(2262, 1484), CV_8UC3, cv::Scalar(0));
    require(!viewport.prepare(valid, { 1131, 742 }, result, { 0, -1, 2262, 1484 }), "crop outside capture accepted");
    require(!viewport.prepare(valid, { 1131, 742 }, result, { 0, 800, 2262, 684 }), "undersized content accepted");
    std::cout << "PASS invalid images, stale geometry, bounds, and no-image input guards\n";
}
