#pragma once

#include <chrono>
#include <condition_variable>
#include <memory>
#include <mutex>
#include <optional>
#include <utility>

#include "Common/Conf.h"

MAA_CTRL_UNIT_NS_BEGIN

template <typename Image>
class CaptureRequest
{
public:
    void complete(std::optional<Image> image)
    {
        {
            std::lock_guard lock(mutex_);
            if (completed_) {
                return;
            }
            image_ = std::move(image);
            completed_at_ = std::chrono::steady_clock::now();
            completed_ = true;
        }
        condition_.notify_all();
    }

    bool completed() const
    {
        std::lock_guard lock(mutex_);
        return completed_;
    }

    std::optional<Image> wait_for(std::chrono::milliseconds timeout)
    {
        std::unique_lock lock(mutex_);
        if (!condition_.wait_for(lock, timeout, [this] { return completed_; })) {
            return std::nullopt;
        }
        return image_;
    }

    std::optional<Image> wait_fresh_for(std::chrono::milliseconds max_age)
    {
        const auto deadline = started_at_ + max_age;
        std::unique_lock lock(mutex_);
        if (!condition_.wait_until(lock, deadline, [this] { return completed_; }) || completed_at_ > deadline) {
            return std::nullopt;
        }
        return image_;
    }

private:
    mutable std::mutex mutex_;
    std::condition_variable condition_;
    bool completed_ = false;
    std::optional<Image> image_;
    const std::chrono::steady_clock::time_point started_at_ = std::chrono::steady_clock::now();
    std::chrono::steady_clock::time_point completed_at_;
};

template <typename Image>
class CaptureRequestGate
{
public:
    std::pair<std::shared_ptr<CaptureRequest<Image>>, bool> join_or_begin()
    {
        std::lock_guard lock(mutex_);
        if (active_ && !active_->completed()) {
            return { active_, false };
        }
        active_ = std::make_shared<CaptureRequest<Image>>();
        return { active_, true };
    }

    std::shared_ptr<CaptureRequest<Image>> begin()
    {
        std::lock_guard lock(mutex_);
        // A timeout does not cancel the OS operation or its authorization dialog.
        if (active_ && !active_->completed()) {
            return nullptr;
        }
        active_ = std::make_shared<CaptureRequest<Image>>();
        return active_;
    }

private:
    std::mutex mutex_;
    std::shared_ptr<CaptureRequest<Image>> active_;
};

MAA_CTRL_UNIT_NS_END
