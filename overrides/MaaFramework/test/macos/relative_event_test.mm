#include <iostream>
#include <stdexcept>

#include "Input/InputUtils.h"

int main()
{
    @autoreleasepool {
        for (const auto delta : { std::pair { 0, 0 }, std::pair { 120, -75 }, std::pair { -280, 100 } }) {
            const CGPoint location = CGPointMake(200, 150);
            CGEventRef event = CGEventCreateMouseEvent(nullptr, kCGEventMouseMoved, location, kCGMouseButtonLeft);
            if (!event) {
                throw std::runtime_error("unable to construct relative mouse event");
            }
            MaaNS::CtrlUnitNs::set_relative_mouse_delta(event, delta.first, delta.second);
            const bool valid = CGEventGetType(event) == kCGEventMouseMoved
                && CGEventGetIntegerValueField(event, kCGMouseEventDeltaX) == delta.first
                && CGEventGetIntegerValueField(event, kCGMouseEventDeltaY) == delta.second
                && CGPointEqualToPoint(CGEventGetLocation(event), location);
            CFRelease(event);
            if (!valid) {
                throw std::runtime_error("relative event payload does not preserve delta or position");
            }
        }
    }
    std::cout << "PASS relative-event payload construction; no events posted to applications\n";
}
