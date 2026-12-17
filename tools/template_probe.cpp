#include <cmath>
#include <filesystem>
#include <iostream>
#include <opencv2/imgcodecs.hpp>
#include <opencv2/imgproc.hpp>
#include "Manager/CloudViewport.h"

static std::pair<double, cv::Point> match(const cv::Mat& image, const cv::Mat& templ)
{
    cv::Mat mask, scores;
    cv::inRange(templ, cv::Scalar(0, 255, 0), cv::Scalar(0, 255, 0), mask);
    cv::matchTemplate(image, templ, scores, cv::TM_CCOEFF_NORMED, ~mask);
    double best = -1;
    cv::Point point;
    for (int y = 0; y < scores.rows; ++y) {
        for (int x = 0; x < scores.cols; ++x) {
            const float score = scores.at<float>(y, x);
            if (std::isfinite(score) && score > best) {
                best = score;
                point = { x, y };
            }
        }
    }
    return { best, point };
}

int main(int argc, char** argv)
{
    if (argc != 3) {
        std::cerr << "usage: template_probe screenshot image-root\n";
        return 2;
    }
    const auto image = cv::imread(argv[1]);
    if (image.empty()) {
        return 2;
    }
    cv::Mat scaled;
    MaaNS::CtrlUnitNs::CloudViewport viewport;
    if (!viewport.prepare(image, { image.cols / 2, image.rows / 2 }, scaled)) {
        std::cerr << "Capture rejected by native viewport; a complete landscape capture is required.\n";
        return 1;
    }
    std::cout << "source=" << image.size() << " uniform-width=" << scaled.size() << '\n';
    for (const auto* name : { "WorldMenu.png", "WorldFactoryActive.png", "WorldFactoryNotActive.png", "WorldMenuBaker.png",
                              "WorldMenuProtocolPass.png", "WorldMenuEvent.png", "WorldMenuOperationalManual.png" }) {
        const auto path = std::filesystem::path(argv[2]) / "SceneManager" / name;
        const auto templ = cv::imread(path.string());
        if (templ.empty()) {
            continue;
        }
        const cv::Rect area = std::string(name).find("Factory") != std::string::npos
            ? cv::Rect(0, 0, 300, 200) : cv::Rect(800, 0, 480, 200);
        double best = -1, best_scale = 0;
        cv::Point at;
        for (int step = 70; step <= 120; ++step) {
            const double scale = step / 100.0;
            cv::Mat candidate;
            cv::resize(templ, candidate, {}, scale, scale, cv::INTER_NEAREST);
            const auto [score, point] = match(scaled(area), candidate);
            if (score > best) {
                best = score;
                best_scale = scale;
                at = point + area.tl();
            }
        }
        const auto [standard_score, standard_at] = match(scaled(area), templ);
        std::cout << name << " template=" << templ.size() << " standard=" << standard_score << " best=" << best
                  << " uniform-scale=" << best_scale << " at=" << at << '\n';
    }
}
