/* phoenix_self_addon.hpp - "phoenix" addon: Phoenix calls itself as a module. */

#pragma once

#include <memory>
#include <string>

#include "../addon.hpp"

namespace addon::builtins {

/* Builtin addon (type "phoenix") that routes an explicit addon request through
   module_mount::createPhoenixSelfCall() -> phoenix::selfcall::IPhoenixSelfCall.
   It never self-offers (consider() == 0): self-calls are explicit only. */
std::shared_ptr<Addon> createPhoenixSelfAddon(const std::string &name);

} // namespace addon::builtins
