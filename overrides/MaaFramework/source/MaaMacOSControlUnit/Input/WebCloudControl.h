#pragma once

#include <map>
#include <string>

#include <meojson/json.hpp>

#include "Base/UnitBase.h"

MAA_CTRL_UNIT_NS_BEGIN

inline constexpr MaaMacOSInputMethod kWebCloudInputMethod = 0x10000;

class WebCloudControl : public InputBase, public ScreencapBase
{
public:
    bool connect() const;
    bool inactive();

    virtual std::optional<cv::Mat> screencap() override;
    virtual MaaControllerFeature get_features() const override;

    virtual bool click(int x, int y) override;
    virtual bool swipe(int x1, int y1, int x2, int y2, int duration) override;
    virtual bool touch_down(int contact, int x, int y, int pressure) override;
    virtual bool touch_move(int contact, int x, int y, int pressure) override;
    virtual bool touch_up(int contact) override;
    virtual bool click_key(int key) override;
    virtual bool input_text(const std::string& text) override;
    virtual bool key_down(int key) override;
    virtual bool key_up(int key) override;
    virtual bool scroll(int dx, int dy) override;
    virtual bool relative_move(int dx, int dy) override;

private:
    bool action(const json::object& value) const;

    std::map<int, cv::Point> pointer_positions_;
};

MAA_CTRL_UNIT_NS_END
