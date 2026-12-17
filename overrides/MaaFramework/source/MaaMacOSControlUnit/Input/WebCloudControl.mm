#include "WebCloudControl.h"

#include <cstdint>
#include <memory>
#include <vector>

#include <Foundation/Foundation.h>
#include <dispatch/dispatch.h>
#include <opencv2/imgcodecs.hpp>
#include <opencv2/imgproc.hpp>

#include "MaaUtils/Logger.h"

MAA_CTRL_UNIT_NS_BEGIN

namespace
{
struct WebResponse
{
    dispatch_semaphore_t done = dispatch_semaphore_create(0);
    bool succeeded = false;
    std::vector<uint8_t> body;

    ~WebResponse() { dispatch_release(done); }
};

std::optional<std::vector<uint8_t>> request(const char* path, const std::string* body = nullptr)
{
    @autoreleasepool {
        NSString* address = [@"http://127.0.0.1:13202" stringByAppendingString:[NSString stringWithUTF8String:path]];
        NSMutableURLRequest* request = [NSMutableURLRequest requestWithURL:[NSURL URLWithString:address]
                                                             cachePolicy:NSURLRequestReloadIgnoringLocalCacheData
                                                         timeoutInterval:5.0];
        request.HTTPMethod = body ? @"POST" : @"GET";
        if (body) {
            [request setValue:@"application/json" forHTTPHeaderField:@"Content-Type"];
            request.HTTPBody = [NSData dataWithBytes:body->data() length:body->size()];
        }

        auto response = std::make_shared<WebResponse>();
        NSURLSessionDataTask* task = [NSURLSession.sharedSession
            dataTaskWithRequest:request
              completionHandler:^(NSData* data, NSURLResponse* url_response, NSError* error) {
                response->succeeded = !error && [url_response isKindOfClass:NSHTTPURLResponse.class]
                                      && static_cast<NSHTTPURLResponse*>(url_response).statusCode == 200;
                if (response->succeeded && data.length) {
                    const auto* begin = static_cast<const uint8_t*>(data.bytes);
                    response->body.assign(begin, begin + data.length);
                }
                dispatch_semaphore_signal(response->done);
              }];
        [task resume];
        if (dispatch_semaphore_wait(response->done, dispatch_time(DISPATCH_TIME_NOW, 5 * NSEC_PER_SEC)) != 0) {
            [task cancel];
            LogError << "Web cloud request timed out" << path;
            return std::nullopt;
        }
        if (!response->succeeded) {
            LogError << "Web cloud request failed" << path;
            return std::nullopt;
        }
        return std::move(response->body);
    }
}
}

bool WebCloudControl::connect() const
{
    return request("/health").has_value();
}

bool WebCloudControl::inactive()
{
    return true;
}

std::optional<cv::Mat> WebCloudControl::screencap()
{
    auto bytes = request("/screenshot");
    if (!bytes || bytes->empty()) {
        return std::nullopt;
    }

    cv::Mat image;
    try {
        image = cv::imdecode(*bytes, cv::IMREAD_COLOR);
    }
    catch (const cv::Exception& error) {
        LogError << "Web cloud screenshot decoding failed" << error.what();
        return std::nullopt;
    }
    if (image.empty() || image.cols < 1280 || image.rows < 720 || image.type() != CV_8UC3
        || std::abs(static_cast<double>(image.cols) / image.rows - 16.0 / 9.0) > 0.002) {
        LogError << "Web cloud screenshot must be 16:9 BGR" << VAR(image.cols) << VAR(image.rows);
        return std::nullopt;
    }
    if (image.cols != 1280 || image.rows != 720) {
        cv::resize(image, image, cv::Size(1280, 720), 0, 0, cv::INTER_AREA);
    }
    return image;
}

MaaControllerFeature WebCloudControl::get_features() const
{
    return MaaControllerFeature_UseMouseDownAndUpInsteadOfClick | MaaControllerFeature_UseKeyboardDownAndUpInsteadOfClick;
}

bool WebCloudControl::action(const json::object& value) const
{
    const std::string body = value.to_string();
    return request("/action", &body).has_value();
}

bool WebCloudControl::click(int, int)
{
    return false;
}

bool WebCloudControl::swipe(int, int, int, int, int)
{
    return false;
}

bool WebCloudControl::touch_down(int contact, int x, int y, int)
{
    if (!action({ { "type", "mouseDown" }, { "contact", contact }, { "x", x }, { "y", y } })) {
        return false;
    }
    pointer_positions_[contact] = { x, y };
    return true;
}

bool WebCloudControl::touch_move(int contact, int x, int y, int)
{
    if (!action({ { "type", "mouseMove" }, { "contact", contact }, { "x", x }, { "y", y } })) {
        return false;
    }
    pointer_positions_[contact] = { x, y };
    return true;
}

bool WebCloudControl::touch_up(int contact)
{
    const auto position = pointer_positions_.find(contact);
    if (position == pointer_positions_.end()) {
        return false;
    }
    const bool result = action(
        { { "type", "mouseUp" }, { "contact", contact }, { "x", position->second.x }, { "y", position->second.y } });
    pointer_positions_.erase(position);
    return result;
}

bool WebCloudControl::click_key(int)
{
    return false;
}

bool WebCloudControl::input_text(const std::string& text)
{
    return action({ { "type", "inputText" }, { "text", text } });
}

bool WebCloudControl::key_down(int key)
{
    return action({ { "type", "keyDown" }, { "key", key } });
}

bool WebCloudControl::key_up(int key)
{
    return action({ { "type", "keyUp" }, { "key", key } });
}

bool WebCloudControl::scroll(int dx, int dy)
{
    return action({ { "type", "scroll" }, { "dx", dx }, { "dy", dy } });
}

bool WebCloudControl::relative_move(int dx, int dy)
{
    return action({ { "type", "relativeMove" }, { "dx", dx }, { "dy", dy } });
}

MAA_CTRL_UNIT_NS_END
