/* runtime_paths.hpp - Resolve project-relative runtime paths without relying on
   the process working directory.

   Production runs the gateway with cwd=C:\WINDOWS\system32 while
   config/phoenix.json carries relative runtime_store paths ("selfMind corpus",
   "study corpus", "study expert weights").  A bare std::ifstream on such a
   path then looks in system32 and fails even though the file exists under the
   project.  Runtime-facing IO therefore resolves relative paths against the
   project root (the directory holding compile.bat+main.cpp / package.json),
   found from the executable location first, then cwd, then the source dir.

   PHOENIX_PROJECT_ROOT is an explicit override for isolated roots/tests; it is
   read on every call so a test can point at its own temporary root. */
#pragma once

#include <cstdlib>
#include <filesystem>
#include <string>
#include <vector>

#ifdef _WIN32
#ifndef WIN32_LEAN_AND_MEAN
#define WIN32_LEAN_AND_MEAN
#endif
#include <windows.h>
#else
#include <unistd.h>
#endif

namespace phoenix {
namespace runtime_paths {

namespace detail {

inline bool looksLikeProjectRoot(const std::filesystem::path &p) {
  std::error_code ec;
  if (p.empty()) return false;
  const bool cppRoot =
      std::filesystem::is_regular_file(p / "compile.bat", ec) &&
      std::filesystem::is_regular_file(p / "main.cpp", ec);
  if (cppRoot) return true;
  if (std::filesystem::is_regular_file(p / "conanfile.txt", ec) &&
      std::filesystem::is_regular_file(p / "main.cpp", ec))
    return true;
  if (std::filesystem::is_regular_file(p / "main.cjs", ec)) return true;
  if (std::filesystem::is_regular_file(p / "package.json", ec)) return true;
  return false;
}

inline std::filesystem::path executableDir() {
#ifdef _WIN32
  wchar_t buf[32768];
  const DWORD n = GetModuleFileNameW(nullptr, buf, static_cast<DWORD>(32768));
  if (n > 0 && n < 32768) {
    std::error_code ec;
    auto p = std::filesystem::path(std::wstring(buf, n)).parent_path();
    if (!p.empty()) return p;
  }
#else
  char buf[4096];
  const ssize_t n = readlink("/proc/self/exe", buf, sizeof(buf) - 1);
  if (n > 0) {
    buf[n] = '\0';
    std::error_code ec;
    auto p = std::filesystem::path(std::string(buf, static_cast<size_t>(n)))
                 .parent_path();
    if (!p.empty()) return p;
  }
#endif
  return {};
}

inline std::filesystem::path detectRoot() {
  std::vector<std::filesystem::path> starts;
  std::error_code ec;
  const auto exeDir = executableDir();
  if (!exeDir.empty()) starts.push_back(exeDir);
  const auto cwd = std::filesystem::current_path(ec);
  if (!ec && !cwd.empty()) starts.push_back(cwd);
  const auto sourceDir =
      std::filesystem::absolute(std::filesystem::path(__FILE__), ec).parent_path();
  if (!ec && !sourceDir.empty()) starts.push_back(sourceDir);

  for (const auto &start : starts) {
    std::filesystem::path cur = start;
    for (int depth = 0; depth < 10 && !cur.empty(); ++depth) {
      if (looksLikeProjectRoot(cur)) return std::filesystem::absolute(cur);
      if (!cur.has_parent_path()) break;
      const auto parent = cur.parent_path();
      if (parent == cur) break;
      cur = parent;
    }
  }
  if (!exeDir.empty()) return std::filesystem::absolute(exeDir);
  if (!cwd.empty()) return std::filesystem::absolute(cwd);
  return std::filesystem::current_path();
}

inline std::filesystem::path cachedRoot() {
  static const std::filesystem::path root = detectRoot();
  return root;
}

}  // namespace detail

/** Project root, independent of process cwd.  An explicit
    PHOENIX_PROJECT_ROOT env value wins and is re-read on every call. */
inline std::filesystem::path projectRoot() {
  if (const char *env = std::getenv("PHOENIX_PROJECT_ROOT")) {
    if (env[0] != '\0') {
      std::error_code ec;
      const auto p = std::filesystem::absolute(std::filesystem::path(env), ec);
      if (!ec) return p.lexically_normal();
      return std::filesystem::path(env).lexically_normal();
    }
  }
  return detail::cachedRoot();
}

inline std::filesystem::path resolvePath(const std::string &path) {
  if (path.empty()) return {};
  std::filesystem::path p(path);
  if (p.is_absolute()) return p.lexically_normal();
  return (projectRoot() / p).lexically_normal();
}

inline std::filesystem::path resolvePath(const std::filesystem::path &path) {
  if (path.empty()) return {};
  if (path.is_absolute()) return path.lexically_normal();
  return (projectRoot() / path).lexically_normal();
}

inline std::string resolveString(const std::string &path) {
  if (path.empty()) return {};
  return resolvePath(path).string();
}

}  // namespace runtime_paths
}  // namespace phoenix
