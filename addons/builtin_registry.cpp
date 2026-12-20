/* builtin_registry.cpp - Builtin addon registry implementation */

#include "builtin_registry.hpp"

#include "cli_json_addon.hpp"
#include "code_edit_addon.hpp"
#include "computer_shell_addon.hpp"
#include "math_addon.hpp"
#include "phoenix_self_addon.hpp"
#include "search_addon.hpp"
#include "ThePlugInForSecurity/security_addon.hpp"
#include "phoenix_config.hpp"

#include <algorithm>
#include <cctype>
#include <cstdlib>
#include <unordered_set>

namespace addon::builtins {

namespace {

std::string lowerCopy(std::string value) {
	std::transform(value.begin(), value.end(), value.begin(), [](unsigned char ch) {
		return static_cast<char>(std::tolower(ch));
	});
	return value;
}

std::unordered_set<std::string> parseSelection(const std::string &selection) {
	std::unordered_set<std::string> out;
	std::string normalized = selection;
	for (char &ch : normalized) {
		if (ch == ';' || ch == '\n' || ch == '\r') {
			ch = ',';
		}
	}
	std::string current;
	for (char ch : normalized) {
		if (ch == ',') {
			if (!current.empty()) {
				out.insert(lowerCopy(current));
				current.clear();
			}
			continue;
		}
		if (!std::isspace(static_cast<unsigned char>(ch))) {
			current.push_back(ch);
		}
	}
	if (!current.empty()) {
		out.insert(lowerCopy(current));
	}
	return out;
}

bool wantsAddon(const std::unordered_set<std::string> &selected, const std::string &name) {
	if (selected.empty()) {
		return true;
	}
	if (selected.count("all") || selected.count("default")) {
		return true;
	}
	if (selected.count("none")) {
		return false;
	}
	return selected.count(lowerCopy(name)) > 0;
}

} // namespace

std::shared_ptr<Addon> createBuiltinAddon(const std::string &type, const std::string &name, std::string *error) {
	if (type == "code-edit" || type == "code_edit" || type == "codeedit") {
		return createCodeEditAddon(name.empty() ? std::string("code-edit") : name);
	}
	if (type == "math") {
		return createMathAddon(name.empty() ? std::string("math") : name);
	}
	if (type == "search") {
		return createSearchAddon(name.empty() ? std::string("search") : name);
	}
	if (type == "computer" || type == "shell" || type == "desktop") {
		return createComputerShellAddon(name.empty() ? std::string("computer") : name);
	}
	if (type == "cli-json" || type == "cli" || type == "cli_json") {
		return createCliJsonAddon(name.empty() ? std::string("cli-json") : name);
	}
	if (type == "security" || type == "thepluginforsecurity" ||
	    type == "memebarrier-security") {
		return createSecurityAddon(name.empty() ? std::string("security") : name);
	}
	if (type == "phoenix" || type == "phoenix-self" || type == "self") {
		return createPhoenixSelfAddon(name.empty() ? std::string("phoenix") : name);
	}
	if (error) *error = "unsupported addon type";
	return nullptr;
}

std::vector<std::shared_ptr<Addon>> createDefaultBuiltinAddons(const std::string &selection) {
	std::vector<std::shared_ptr<Addon>> out;
	const auto selected = parseSelection(selection);
	if (wantsAddon(selected, "math")) {
		out.push_back(createMathAddon("math"));
	}
	if (wantsAddon(selected, "search")) {
		out.push_back(createSearchAddon("search"));
	}
	if (wantsAddon(selected, "computer")) {
		out.push_back(createComputerShellAddon("computer"));
	}
	if (wantsAddon(selected, "cli-json") || wantsAddon(selected, "cli")) {
		out.push_back(createCliJsonAddon("cli-json"));
	}
	/* Phoenix self-call addon: always mounted, explicit requests only
	   (consider() returns 0, so it never self-offers). */
	if (wantsAddon(selected, "phoenix")) {
		out.push_back(createPhoenixSelfAddon("phoenix"));
	}
	/* Security is optional. Default off unless env/config/selection asks. */
	const char *secEnv = std::getenv("PHOENIX_SECURITY_ENABLED");
	const bool envOn = secEnv && (*secEnv == '1' || *secEnv == 't' || *secEnv == 'T' ||
	                              *secEnv == 'y' || *secEnv == 'Y');
	const bool configOn = phoenix::cfgOr<bool>("addons.security.enabled", false);
	const bool named =
	    selected.count("security") > 0 || selected.count("thepluginforsecurity") > 0;
	if (!selected.count("none") && (envOn || configOn || named)) {
		out.push_back(createSecurityAddon("security"));
	}
	return out;
}

} // namespace addon::builtins

namespace addon {

std::shared_ptr<AddonManager> createDefaultAddons(const std::string &builtinSelection) {
	auto mgr = std::make_shared<AddonManager>();
	for (auto &builtinAddon : builtins::createDefaultBuiltinAddons(builtinSelection)) {
		mgr->registerAddon(builtinAddon);
	}
	return mgr;
}

} // namespace addon
