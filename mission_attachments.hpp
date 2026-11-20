/* mission_attachments.hpp - race-safe attachments.json access (v10.1).

   The async matrix channel made attachments.json a concurrent read-modify-write
   target: burst attaches from drogon HTTP workers (Pattern C in
   doc/v10.1/race_review_io_matrix.md), plus the deliberator reading the same
   file on several mission threads (missionDelibLock=false).  A plain truncating
   workspaceExecute write loses updates and can hand a reader a torn JSON (which
   the old code then "repaired" by resetting att = {} and wiping entries).

   This header gives ONE process-wide mutex for the file, an atomic publish
   (write temp + MOVEFILE_REPLACE_EXISTING), and helpers so writers and readers
   share the same lock.  Attachments are small; a single mutex is enough.
*/
#pragma once

#include <filesystem>
#include <fstream>
#include <iterator>
#include <mutex>
#include <string>

#include <nlohmann/json.hpp>

#include "mission_workspace.hpp"

#ifdef _WIN32
#ifndef WIN32_LEAN_AND_MEAN
#define WIN32_LEAN_AND_MEAN
#endif
#include <windows.h>
#endif

namespace phoenix {
namespace mission {

/* One mutex for every attachments.json access in the process. */
inline std::mutex &attachmentsFileMutex() {
    static std::mutex fileMutex;
    return fileMutex;
}

inline std::filesystem::path attachmentsFilePath(const std::string &workspaceRoot,
                                                 const std::string &missionId) {
    return std::filesystem::absolute(std::filesystem::path(workspaceRoot)) /
           sanitizeScope(missionId) / "attachments.json";
}

/* Read + parse (caller may or may not hold the file mutex). */
inline nlohmann::json attachmentsLoad(const std::string &workspaceRoot,
                                      const std::string &missionId) {
    std::ifstream in(attachmentsFilePath(workspaceRoot, missionId), std::ios::binary);
    if (!in) return nlohmann::json::object();
    std::string body((std::istreambuf_iterator<char>(in)),
                     std::istreambuf_iterator<char>());
    auto doc = nlohmann::json::parse(body, nullptr, false);
    if (doc.is_discarded() || !doc.is_object()) return nlohmann::json::object();
    return doc;
}

/* Atomic replace: write a sibling temp file, then move-with-replace over the
   real file, so a concurrent reader can never observe a truncated document.
   The caller must hold attachmentsFileMutex(). */
inline bool attachmentsStoreAtomic(const std::string &workspaceRoot,
                                   const std::string &missionId,
                                   const nlohmann::json &doc) {
    std::error_code ec;
    const std::filesystem::path path = attachmentsFilePath(workspaceRoot, missionId);
    std::filesystem::create_directories(path.parent_path(), ec);
    const std::string tmp = path.string() + ".tmp";
    {
        std::ofstream out(tmp, std::ios::binary | std::ios::trunc);
        if (!out) return false;
        const std::string body = doc.dump();
        out.write(body.data(), static_cast<std::streamsize>(body.size()));
        out.flush();
        if (!out) {
            std::filesystem::remove(tmp, ec);
            return false;
        }
    }
#ifdef _WIN32
    if (!MoveFileExA(tmp.c_str(), path.string().c_str(), MOVEFILE_REPLACE_EXISTING)) {
        std::filesystem::remove(tmp, ec);
        return false;
    }
#else
    std::filesystem::rename(tmp, path, ec);
    if (ec) {
        std::filesystem::remove(tmp, ec);
        return false;
    }
#endif
    return true;
}

/* Atomic read-modify-write: fn(json &doc) mutates the document under the file
   lock; the result is published atomically. */
template <class Fn>
bool attachmentsUpdate(const std::string &workspaceRoot,
                       const std::string &missionId, Fn &&fn) {
    std::lock_guard<std::mutex> lock(attachmentsFileMutex());
    nlohmann::json doc = attachmentsLoad(workspaceRoot, missionId);
    fn(doc);
    return attachmentsStoreAtomic(workspaceRoot, missionId, doc);
}

/* Reader snapshot: same lock, so no torn JSON and no lost-update window. */
inline nlohmann::json attachmentsSnapshot(const std::string &workspaceRoot,
                                          const std::string &missionId) {
    std::lock_guard<std::mutex> lock(attachmentsFileMutex());
    return attachmentsLoad(workspaceRoot, missionId);
}

}  // namespace mission
}  // namespace phoenix
