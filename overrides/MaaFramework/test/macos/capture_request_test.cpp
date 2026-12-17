#include <chrono>
#include <iostream>
#include <stdexcept>
#include <thread>
#include <vector>

#include "Screencap/CaptureRequest.h"

using namespace std::chrono_literals;
using MaaNS::CtrlUnitNs::CaptureRequestGate;

static void require(bool passed, const char* message)
{
    if (!passed) {
        throw std::runtime_error(message);
    }
}

int main()
{
    CaptureRequestGate<int> gate;
    auto first = gate.begin();
    require(first != nullptr, "first request rejected");
    require(!first->wait_for(1ms), "pending request returned an image");
    require(!gate.begin(), "timeout allowed another OS request");
    std::vector<std::thread> callers;
    for (int i = 0; i < 20; ++i) {
        callers.emplace_back([&] { require(!gate.begin(), "concurrent request bypassed gate"); });
    }
    for (auto& caller : callers) {
        caller.join();
    }
    std::thread completion([first] { first->complete(17); });
    require(first->wait_for(1s) == 17, "callback result was not delivered");
    completion.join();
    auto second = gate.begin();
    require(second != nullptr && second != first, "completed request was not replaced");
    first->complete(99);
    require(!second->wait_for(1ms), "late callback contaminated newer request");
    second->complete(std::nullopt);
    require(second->completed(), "failure did not release gate");
    require(gate.begin() != nullptr, "failed capture prevented subsequent request");
    CaptureRequestGate<int> shared_gate;
    auto [shared, submit] = shared_gate.join_or_begin();
    require(submit, "first shared caller must submit the OS request");
    auto [joined, resubmit] = shared_gate.join_or_begin();
    require(joined == shared && !resubmit, "pending caller must join without another OS request");
    std::thread shared_completion([shared] { shared->complete(31); });
    require(joined->wait_for(1s) == 31, "joined caller did not receive the pending result");
    shared_completion.join();
    auto [fresh, fresh_submit] = shared_gate.join_or_begin();
    require(fresh != shared && fresh_submit, "next caller must request a fresh frame after completion");
    require(!fresh->wait_fresh_for(1ms), "pending fresh frame did not time out");
    fresh->complete(42);
    require(!fresh->wait_fresh_for(1ms), "late frame was reused for recognition");
    std::shared_ptr<MaaNS::CtrlUnitNs::CaptureRequest<int>> survivor;
    {
        CaptureRequestGate<int> destroyed;
        survivor = destroyed.begin();
    }
    survivor->complete(23);
    require(survivor->wait_for(1ms) == 23, "callback did not survive owner destruction");
    std::cout << "PASS timeout, concurrent callers, late callback, failure, owner lifetime\n";
}
