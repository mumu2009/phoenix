/* io_matrix_artifact_store.hpp - race-safe publication of matrix artifacts.

   doc/v10.1/race_review_io_matrix.md R2: the async producer used to remove the
   final <key>.f32/<key>.json pair under MatrixProducer::mu_ and then rename the
   temp files into place OUTSIDE the lock, while readers (HTTP attach paths and
   several deliberator threads) took no lock.  That exposes mixed states
   (old meta + new f32) and duplicate in-flight submits for the same content key
   widened the window.

   This store owns a process-wide artifact mutex used by BOTH publication
   (publishPublish) and reading (readArtifact).  Publication writes the two temp
   files (already produced by the runner/service) over the final names with
   MOVEFILE_REPLACE_EXISTING while holding the lock, so readers see either the
   complete old pair or the complete new pair.  Row dimension is generic (>0):
   the matrix path is never forced through 128-d.
*/
#pragma once

#include <algorithm>
#include <cmath>
#include <cstdint>
#include <filesystem>
#include <fstream>
#include <mutex>
#include <string>
#include <vector>

#include <nlohmann/json.hpp>

#ifdef _WIN32
#ifndef WIN32_LEAN_AND_MEAN
#define WIN32_LEAN_AND_MEAN
#endif
#include <windows.h>
#endif

namespace phoenix {
namespace io {
namespace matrixstore {

inline std::mutex &artifactMutex() {
    static std::mutex artifactMutex_;
    return artifactMutex_;
}

inline std::string artifactPath(const std::string &dir, const std::string &key,
                                const char *ext) {
    return (std::filesystem::path(dir) / (key + ext)).string();
}

struct Meta {
    bool ok = false;
    int rows = 0;
    int dim = 0;
    int sourceRows = 0;
    std::string error;
    std::string source;
};

inline bool readMeta(const std::string &metaPath, Meta &out) {
    std::ifstream in(metaPath);
    if (!in) return false;
    try {
        nlohmann::json j;
        in >> j;
        out.ok = j.value("ok", false);
        out.rows = j.value("rows", 0);
        out.dim = j.value("dim", 0);
        out.sourceRows = j.value("sourceRows", out.rows);
        out.error = j.value("error", std::string());
        out.source = j.value("source", std::string());
        return true;
    } catch (...) {
        return false;
    }
}

/* Publish the two temp files over <dir>/<key>.{f32,json} atomically with
   respect to readArtifact().  Caller passes the temp paths the runner/service
   already produced. */
inline bool publishArtifact(const std::string &dir, const std::string &key,
                            const std::string &tmpF32, const std::string &tmpMeta) {
    std::error_code ec;
    std::filesystem::create_directories(dir, ec);
    std::lock_guard<std::mutex> lock(artifactMutex());
    const std::string finalF32 = artifactPath(dir, key, ".f32");
    const std::string finalMeta = artifactPath(dir, key, ".json");
#ifdef _WIN32
    if (!MoveFileExA(tmpF32.c_str(), finalF32.c_str(), MOVEFILE_REPLACE_EXISTING)) {
        return false;
    }
    if (!MoveFileExA(tmpMeta.c_str(), finalMeta.c_str(), MOVEFILE_REPLACE_EXISTING)) {
        return false;
    }
#else
    std::filesystem::rename(tmpF32, finalF32, ec);
    if (ec) return false;
    std::filesystem::rename(tmpMeta, finalMeta, ec);
    if (ec) return false;
#endif
    return true;
}

/* Read a published artifact under the same lock.  Validates the meta/f32 size
   pair; caps the row count only at the view layer (0 = all rows). */
inline bool readArtifact(const std::string &dir, const std::string &key,
                         std::vector<std::vector<float>> &rows, int &dim,
                         int maxRows) {
    rows.clear();
    dim = 0;
    std::lock_guard<std::mutex> lock(artifactMutex());
    Meta meta;
    const std::string metaPath = artifactPath(dir, key, ".json");
    const std::string f32Path = artifactPath(dir, key, ".f32");
    if (!readMeta(metaPath, meta) || !meta.ok || meta.rows <= 0 || meta.dim <= 0)
        return false;
    std::error_code ec;
    const auto size = std::filesystem::file_size(f32Path, ec);
    if (ec) return false;
    if (size != static_cast<std::uintmax_t>(meta.rows) *
                     static_cast<std::uintmax_t>(meta.dim) * sizeof(float)) {
        return false;
    }
    std::ifstream in(f32Path, std::ios::binary);
    if (!in) return false;
    std::vector<float> flat(static_cast<size_t>(meta.rows) *
                            static_cast<size_t>(meta.dim));
    in.read(reinterpret_cast<char *>(flat.data()),
            static_cast<std::streamsize>(flat.size() * sizeof(float)));
    if (!in) return false;
    int keep = meta.rows;
    if (maxRows > 0 && keep > maxRows) keep = maxRows;
    std::vector<int> idx;
    idx.reserve(static_cast<size_t>(keep));
    if (keep == meta.rows) {
        for (int i = 0; i < keep; ++i) idx.push_back(i);
    } else {
        for (int i = 0; i < keep; ++i) {
            idx.push_back(static_cast<int>(std::llround(
                static_cast<double>(i) * (meta.rows - 1) / std::max(1, keep - 1))));
        }
    }
    rows.reserve(static_cast<size_t>(keep));
    for (int r : idx) {
        const float *base = flat.data() + static_cast<size_t>(r) *
                                            static_cast<size_t>(meta.dim);
        rows.emplace_back(base, base + meta.dim);
    }
    dim = meta.dim;
    return true;
}

}  // namespace matrixstore
}  // namespace io
}  // namespace phoenix
