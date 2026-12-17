#pragma once

#include <cstdint>
#include <meojson/json.hpp>

#include "Common/Conf.h"

MAA_CTRL_UNIT_NS_BEGIN

json::object macos_runtime_state(uint32_t window_id);

MAA_CTRL_UNIT_NS_END
