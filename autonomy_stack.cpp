/* autonomy_stack.cpp - Autonomy stack implementation */

#include "autonomy_stack.hpp"
#include "replica_trace.hpp"
#include "runtime_paths.hpp"
#include "inference_abort.hpp"
#include "mission_reply_parse.hpp"
#include "mission_workspace.hpp"
#include "summon_registry.hpp"
#include "logic_engine.hpp"
#include "study_population_features.hpp"

#include "addons/builtin_registry.hpp"
#include "phoenix_config.hpp"

#include <algorithm>
#include <chrono>
#include <cmath>
#include <filesystem>
#include <fstream>
#include <future>
#include <iomanip>
#include <iostream>
#include <sstream>
#include <unordered_set>

namespace autonomy {

namespace {

int64_t nowMs() {
    return std::chrono::duration_cast<std::chrono::milliseconds>(
               std::chrono::system_clock::now().time_since_epoch())
        .count();
}

/* Dump first, then replace. Opening the destination before dump()
   truncates it; a later dump throw (invalid UTF-8) left a 0-byte file. */
bool persistAutonomyStateFile(const std::string &persistPath, const nlohmann::json &state) {
    if (persistPath.empty())
        return false;
    std::string body;
    try {
        body = state.dump(2, ' ', false, nlohmann::json::error_handler_t::replace);
    } catch (const std::exception &e) {
        std::cerr << "[autonomy-state] dump failed, destination left untouched: "
                  << e.what() << std::endl;
        return false;
    } catch (...) {
        std::cerr << "[autonomy-state] dump failed, destination left untouched" << std::endl;
        return false;
    }
    if (body.size() < 2) {
        std::cerr << "[autonomy-state] refused empty dump" << std::endl;
        return false;
    }
    const std::filesystem::path path(persistPath);
    std::error_code ec;
    if (!path.parent_path().empty()) {
        std::filesystem::create_directories(path.parent_path(), ec);
        if (ec) {
            std::cerr << "[autonomy-state] mkdir failed: " << ec.message() << std::endl;
            return false;
        }
    }
    const std::filesystem::path tmp(path.string() + ".tmp");
    const std::filesystem::path bak(path.string() + ".bak");
    {
        std::ofstream f(tmp, std::ios::binary | std::ios::trunc);
        if (!f) {
            std::cerr << "[autonomy-state] temp open failed" << std::endl;
            return false;
        }
        f.write(body.data(), static_cast<std::streamsize>(body.size()));
        f.flush();
        if (!f) {
            std::cerr << "[autonomy-state] temp write failed" << std::endl;
            std::filesystem::remove(tmp, ec);
            return false;
        }
    }
    std::filesystem::remove(bak, ec);
    ec.clear();
    if (std::filesystem::exists(path)) {
        std::filesystem::rename(path, bak, ec);
        if (ec) {
            std::cerr << "[autonomy-state] could not move existing file aside: "
                      << ec.message() << std::endl;
            std::filesystem::remove(tmp, ec);
            return false;
        }
    }
    ec.clear();
    std::filesystem::rename(tmp, path, ec);
    if (ec) {
        std::cerr << "[autonomy-state] rename temp failed: " << ec.message() << std::endl;
        std::error_code ec2;
        if (std::filesystem::exists(bak))
            std::filesystem::rename(bak, path, ec2);
        std::filesystem::remove(tmp, ec2);
        return false;
    }
    std::filesystem::remove(bak, ec);
    return true;
}

double clampDouble(double v, double lo, double hi) {
    return std::max(lo, std::min(hi, v));
}

int clampInt(int v, int lo, int hi) {
    return std::max(lo, std::min(hi, v));
}

std::string trimLocal(const std::string &value) {
    std::size_t start = value.find_first_not_of(" \t\r\n");
    if (start == std::string::npos) {
        return std::string();
    }
    std::size_t end = value.find_last_not_of(" \t\r\n");
    return value.substr(start, end - start + 1);
}

std::string lowerLocal(std::string value) {
    std::transform(value.begin(), value.end(), value.begin(), [](unsigned char ch) {
        return static_cast<char>(std::tolower(ch));
    });
    return value;
}

void padActionEmbedding(std::vector<float> &emb, size_t targetDim) {
    while (emb.size() < targetDim) emb.push_back(0.0f);
    if (emb.size() > targetDim) emb.resize(targetDim);
}

/* Plan / ingest writes go to a MemoryScope bucket.  The process
   agiController_ is only the clone template — never the live learner. */
phoenix::memory::MemoryScope resolveAgiWriteScope(const json &payload) {
    auto s = phoenix::memory::memoryScopeFromPayload(payload);
    if (s.id != "anonymous")
        return s;
    const auto cur = phoenix::memory::currentMemoryScope();
    if (cur.id != "anonymous")
        return cur;
    return s;
}

std::vector<float> oneHotEmbedding(size_t index, size_t dim) {
    std::vector<float> out(dim, 0.0f);
    if (index < dim) out[index] = 1.0f;
    return out;
}

std::string truncateLocal(const std::string &value, std::size_t maxChars) {
    if (maxChars == 0 || value.size() <= maxChars) {
        return value;
    }
    if (maxChars <= 3) {
        return value.substr(0, maxChars);
    }
    return value.substr(0, maxChars - 3) + "...";
}

void appendUniqueString(std::vector<std::string> &items,
                        std::unordered_set<std::string> &seen,
                        const std::string &value,
                        std::size_t maxCount,
                        std::size_t maxChars = 0) {
    if (items.size() >= maxCount) {
        return;
    }
    std::string normalized = trimLocal(value);
    if (maxChars > 0) {
        normalized = truncateLocal(normalized, maxChars);
    }
    if (normalized.empty()) {
        return;
    }
    const std::string lowered = lowerLocal(normalized);
    if (!seen.insert(lowered).second) {
        return;
    }
    items.push_back(normalized);
}

std::vector<std::string> collectStrings(const json &value, std::size_t maxCount) {
    std::vector<std::string> out;
    std::unordered_set<std::string> seen;
    if (value.is_string()) {
        appendUniqueString(out, seen, value.get<std::string>(), maxCount);
        return out;
    }
    if (!value.is_array()) {
        return out;
    }
    for (const auto &entry : value) {
        if (!entry.is_string()) {
            continue;
        }
        appendUniqueString(out, seen, entry.get<std::string>(), maxCount);
        if (out.size() >= maxCount) {
            break;
        }
    }
    return out;
}

json toJsonArray(const std::vector<std::string> &items) {
    json out = json::array();
    for (const auto &item : items) {
        out.push_back(item);
    }
    return out;
}

std::string joinStringsLocal(const std::vector<std::string> &items, const std::string &separator) {
    std::ostringstream oss;
    for (std::size_t index = 0; index < items.size(); ++index) {
        if (index > 0) {
            oss << separator;
        }
        oss << items[index];
    }
    return oss.str();
}

json buildSeedChecklist(const std::string &mission) {
    json checklist = json::array();
    if (!mission.empty()) {
        checklist.push_back("stay aligned with the startup mission");
        checklist.push_back("prefer actions that produce observable outcomes");
    }
    return checklist;
}

json buildSeedQuestions(const std::string &mission) {
    json questions = json::array();
    if (!mission.empty()) {
        questions.push_back("what next step best advances the startup mission with observable evidence?");
    }
    return questions;
}

json buildSeedHypotheses(const std::string &mission) {
    json hypotheses = json::array();
    if (!mission.empty()) {
        hypotheses.push_back("the startup mission can be advanced by staged planning and evidence-backed iteration");
    }
    return hypotheses;
}

json buildSeedSimulationTargets(const std::string &mission) {
    json targets = json::array();
    if (!mission.empty()) {
        targets.push_back("simulate the expected next state after the first autonomous step");
    }
    return targets;
}

json buildCognitionHead(const std::string &name,
                        int priority,
                        double weight,
                        const std::string &trigger,
                        const std::vector<std::string> &focus,
                        const std::vector<std::string> &queuedActions,
                        const std::vector<std::string> &triggerEvents) {
    return json{{"name", name},
                {"priority", clampInt(priority, 0, 100)},
                {"weight", clampDouble(weight, 0.0, 1.0)},
                {"trigger", trimLocal(trigger)},
                {"focus", toJsonArray(focus)},
                {"queuedActions", toJsonArray(queuedActions)},
                {"triggerEvents", toJsonArray(triggerEvents)},
                {"active", !focus.empty() || !queuedActions.empty() || !triggerEvents.empty()}};
}

double cognitionHeadScore(const json &head) {
    const double weight = clampDouble(head.value("weight", 0.0), 0.0, 1.0);
    const double priority = clampDouble(head.value("priority", 0) / 100.0, 0.0, 1.0);
    return clampDouble((weight * 0.65) + (priority * 0.35), 0.0, 1.0);
}

void sortCognitionHeads(std::vector<json> &heads) {
    std::sort(heads.begin(), heads.end(), [](const json &a, const json &b) {
        const double scoreA = cognitionHeadScore(a);
        const double scoreB = cognitionHeadScore(b);
        if (std::abs(scoreA - scoreB) > 1e-6) {
            return scoreA > scoreB;
        }
        const int priorityA = a.value("priority", 0);
        const int priorityB = b.value("priority", 0);
        if (priorityA != priorityB) {
            return priorityA > priorityB;
        }
        return a.value("name", std::string()) < b.value("name", std::string());
    });
}

} // namespace

json buildCognitionAutonomySeedPayload(const std::string &sessionId,
                                const std::string &mission,
                                double uncertainty) {
    const std::string normalizedSessionId = trimLocal(sessionId);
    const std::string normalizedMission = truncateLocal(trimLocal(mission), 240);
    const double boundedUncertainty = clampDouble(uncertainty, 0.0, 1.0);
    return json{{"sessionId", normalizedSessionId},
             {"reply", normalizedMission},
             {"seedMission", normalizedMission},
             {"autonomySource", "startup-seed"},
             {"worldUncertainty", boundedUncertainty},
             {"worldReflectionSuggested", boundedUncertainty >= 0.45},
             {"verify", json{{"score", 0.0}}},
             {"reasoningAgenda",
              json{{"hypotheses", buildSeedHypotheses(normalizedMission)},
                  {"openQuestions", buildSeedQuestions(normalizedMission)},
                  {"nextStep", normalizedMission.empty() ? std::string() : "decompose the startup mission into concrete subgoals and verification steps"},
                  {"shouldReflect", boundedUncertainty >= 0.45},
                  {"reflectionReason", "startup autonomy seed mission requires an initial plan"},
                  {"uncertainty", boundedUncertainty}}},
             {"responsePlan",
              json{{"goalFrame", normalizedMission},
                  {"simulationTargets", buildSeedSimulationTargets(normalizedMission)},
                  {"critiqueChecklist", buildSeedChecklist(normalizedMission)},
                  {"revisionBudget", boundedUncertainty}}}};
}

TransformerClusterManager::TransformerClusterManager() {
    nodes_.push_back(Node{"local-a", "local://transformer/a", 1.0, 0, 0, 0, 0, 80.0, true, ""});
    nodes_.push_back(Node{"local-b", "local://transformer/b", 1.0, 0, 0, 0, 0, 90.0, true, ""});
    nodes_.push_back(Node{"local-c", "local://transformer/c", 1.0, 0, 0, 0, 0, 95.0, true, ""});
}

json TransformerClusterManager::status() const {
    std::lock_guard<std::mutex> lock(mu_);
    json nodes = json::array();
    for (const auto &n : nodes_) {
        nodes.push_back(json{{"id", n.id},
                             {"endpoint", n.endpoint},
                             {"weight", n.weight},
                             {"inflight", n.inflight},
                             {"routed", n.routed},
                             {"success", n.success},
                             {"failure", n.failure},
                             {"emaLatencyMs", n.emaLatencyMs},
                             {"healthy", n.healthy},
                             {"lastError", n.lastError}});
    }
    return json{{"ok", true}, {"result", json{{"nodes", nodes}, {"nextRouteSeq", routeSeq_.load() + 1}}}};
}

json TransformerClusterManager::updateNodes(const json &payload) {
    if (!payload.contains("nodes") || !payload["nodes"].is_array()) {
        return json{{"ok", false}, {"error", "nodes array required"}};
    }
    std::unique_lock<std::mutex> lock(mu_);
    std::vector<Node> next;
    for (const auto &item : payload["nodes"]) {
        if (!item.is_object()) continue;
        Node n;
        n.id = item.value("id", std::string());
        n.endpoint = item.value("endpoint", std::string());
        n.weight = clampDouble(item.value("weight", 1.0), 0.1, 20.0);
        n.healthy = item.value("healthy", true);
        if (!n.id.empty() && !n.endpoint.empty()) {
            next.push_back(n);
        }
    }
    if (next.empty()) {
        return json{{"ok", false}, {"error", "no valid nodes"}};
    }
    nodes_ = std::move(next);
    lock.unlock();
    return status();
}

json TransformerClusterManager::pickNode(const json &request) {
    std::lock_guard<std::mutex> lock(mu_);
    if (nodes_.empty()) {
        return json{{"ok", false}, {"error", "cluster empty"}};
    }

    const int maxTokens = request.value("maxTokens", 128);
    const bool preferLowLatency = request.value("preferLowLatency", true);
    const double tokenPenalty = clampDouble(maxTokens / 512.0, 0.0, 2.0);

    int chosen = -1;
    double bestScore = std::numeric_limits<double>::max();
    for (int i = 0; i < (int)nodes_.size(); ++i) {
        auto &n = nodes_[i];
        double healthPenalty = n.healthy ? 0.0 : 1000.0;
        double inflightPenalty = (double)n.inflight / std::max(0.1, n.weight);
        double latencyPenalty = preferLowLatency ? (n.emaLatencyMs / 100.0) : 0.0;
        double score = inflightPenalty + latencyPenalty + tokenPenalty + healthPenalty;
        if (score < bestScore) {
            bestScore = score;
            chosen = i;
        }
    }

    if (chosen < 0) {
        return json{{"ok", false}, {"error", "no routable node"}};
    }

    auto &node = nodes_[chosen];
    node.inflight += 1;
    node.routed += 1;
    uint64_t rid = routeSeq_.fetch_add(1) + 1;

    return json{{"ok", true},
                {"result", json{{"routeId", rid},
                                 {"nodeId", node.id},
                                 {"endpoint", node.endpoint},
                                 {"score", bestScore},
                                 {"inflight", node.inflight}}}};
}

json TransformerClusterManager::feedback(const json &payload) {
    std::string nodeId = payload.value("nodeId", std::string());
    double latencyMs = clampDouble(payload.value("latencyMs", 120.0), 1.0, 60000.0);
    bool success = payload.value("success", true);
    std::string error = payload.value("error", std::string());

    std::lock_guard<std::mutex> lock(mu_);
    for (auto &n : nodes_) {
        if (n.id != nodeId) continue;
        n.inflight = std::max(0, n.inflight - 1);
        if (success) n.success += 1;
        else n.failure += 1;
        n.emaLatencyMs = 0.85 * n.emaLatencyMs + 0.15 * latencyMs;
        n.healthy = success || n.failure < n.success + 5;
        if (!success) n.lastError = error;
        return json{{"ok", true}, {"result", json{{"nodeId", n.id}, {"healthy", n.healthy}, {"emaLatencyMs", n.emaLatencyMs}}}};
    }

    return json{{"ok", false}, {"error", "node not found"}};
}

SpiderAutonomyManager::SpiderAutonomyManager() {
    banPatterns_ = {"javascript:", "data:text/html", "about:blank"};
}

json SpiderAutonomyManager::status() const {
    std::lock_guard<std::mutex> lock(mu_);
    return json{{"ok", true},
                {"result", json{{"enabled", enabled_},
                                 {"iteration", iteration_},
                                 {"crawlDepth", crawlDepth_},
                                 {"maxPages", maxPages_},
                                 {"intervalSec", intervalSec_},
                                 {"selfHeal", selfHeal_},
                                 {"banPatterns", banPatterns_},
                                 {"lastAdaptAtMs", lastAdaptAtMs_}}}};
}

json SpiderAutonomyManager::adapt(const json &payload, const json &monitoring) {
    std::unique_lock<std::mutex> lock(mu_);
    enabled_ = payload.value("enabled", enabled_);
    if (!enabled_) {
        lock.unlock();
        return status();
    }

    double avgMs = 0.0;
    if (monitoring.is_object() && monitoring.contains("routes") && monitoring["routes"].is_object()) {
        const auto &routes = monitoring["routes"];
        if (routes.contains("/api/chat") && routes["/api/chat"].is_object()) {
            avgMs = routes["/api/chat"].value("avgMs", 0.0);
        }
    }

    if (avgMs > 1200.0) {
        intervalSec_ = clampInt(intervalSec_ + 10, 20, 300);
        maxPages_ = clampInt((int)std::round(maxPages_ * 0.8), 64, 2048);
    } else if (avgMs > 1.0 && avgMs < 450.0) {
        intervalSec_ = clampInt(intervalSec_ - 2, 10, 300);
        maxPages_ = clampInt((int)std::round(maxPages_ * 1.1), 64, 4096);
    }

    if (payload.contains("crawlDepth") && payload["crawlDepth"].is_number_integer()) {
        crawlDepth_ = clampInt(payload["crawlDepth"].get<int>(), 1, 8);
    }
    if (payload.contains("banPatterns") && payload["banPatterns"].is_array()) {
        banPatterns_.clear();
        for (const auto &x : payload["banPatterns"]) {
            if (x.is_string()) banPatterns_.push_back(x.get<std::string>());
        }
    }

    iteration_ += 1;
    lastAdaptAtMs_ = nowMs();
    lock.unlock();
    return status();
}

OptimizerAutonomyManager::OptimizerAutonomyManager() = default;

json OptimizerAutonomyManager::status() const {
    std::lock_guard<std::mutex> lock(mu_);
    return json{{"ok", true},
                {"result", json{{"enabled", enabled_},
                                 {"iteration", iteration_},
                                 {"devicePolicy", devicePolicy_},
                                 {"workerProcesses", workerProcesses_},
                                 {"workerThreads", workerThreads_},
                                 {"useGpu", useGpu_},
                                 {"useNpu", useNpu_},
                                 {"lastIterAtMs", lastIterAtMs_}}}};
}

json OptimizerAutonomyManager::iterate(const json &payload, const json &monitoring, const json &transformerParams) {
    std::unique_lock<std::mutex> lock(mu_);
    enabled_ = payload.value("enabled", enabled_);
    if (!enabled_) {
        lock.unlock();
        return status();
    }

    double avgMs = 0.0;
    double errRate = 0.0;
    if (monitoring.is_object() && monitoring.contains("routes") && monitoring["routes"].is_object()) {
        auto routes = monitoring["routes"];
        if (routes.contains("/api/transformer/chat") && routes["/api/transformer/chat"].is_object()) {
            avgMs = routes["/api/transformer/chat"].value("avgMs", 0.0);
            errRate = routes["/api/transformer/chat"].value("errorRate", 0.0);
        }
    }

    json patch = json::object();
    int nLayers = transformerParams.value("nLayers", 4);
    int dModel = transformerParams.value("dModel", 128);

    if (avgMs > 900.0 || errRate > 0.2) {
        patch["nLayers"] = clampInt(nLayers - 1, 2, 12);
        patch["dModel"] = clampInt(dModel - 16, 64, 512);
        workerThreads_ = clampInt(workerThreads_ + 1, 2, 16);
    } else if (avgMs > 1.0 && avgMs < 350.0 && errRate < 0.05) {
        patch["nLayers"] = clampInt(nLayers + 1, 2, 12);
        patch["dModel"] = clampInt(dModel + 16, 64, 512);
    }

    if (payload.contains("devicePolicy") && payload["devicePolicy"].is_string()) {
        devicePolicy_ = payload["devicePolicy"].get<std::string>();
    }
    if (devicePolicy_ == "gpu") {
        useGpu_ = true;
        useNpu_ = false;
    } else if (devicePolicy_ == "npu") {
        useNpu_ = true;
        useGpu_ = false;
    } else if (devicePolicy_ == "hybrid") {
        useGpu_ = true;
        useNpu_ = true;
    } else {
        useGpu_ = false;
        useNpu_ = false;
    }

    iteration_ += 1;
    lastIterAtMs_ = nowMs();

    json optimizerStatus = json{{"enabled", enabled_},
                                {"iteration", iteration_},
                                {"devicePolicy", devicePolicy_},
                                {"workerProcesses", workerProcesses_},
                                {"workerThreads", workerThreads_},
                                {"useGpu", useGpu_},
                                {"useNpu", useNpu_},
                                {"lastIterAtMs", lastIterAtMs_}};

    return json{{"ok", true},
                {"result", json{{"optimizer", optimizerStatus},
                                 {"transformerPatch", patch},
                                 {"perfPlan", json{{"workerProcesses", workerProcesses_},
                                                    {"workerThreads", workerThreads_},
                                                    {"devicePolicy", devicePolicy_},
                                                    {"useGpu", useGpu_},
                                                    {"useNpu", useNpu_}}}}}};
}

json OptimizerAutonomyManager::applyPerfProfile(const json &payload, const json &transformerParams) {
    std::lock_guard<std::mutex> lock(mu_);
    std::string profile = payload.value("profile", std::string("balanced"));
    json patch = json::object();

    int nLayers = transformerParams.value("nLayers", 4);
    int dModel = transformerParams.value("dModel", 128);

    if (profile == "throughput") {
        workerThreads_ = clampInt(payload.value("workerThreads", 8), 2, 32);
        workerProcesses_ = clampInt(payload.value("workerProcesses", 2), 1, 16);
        devicePolicy_ = payload.value("devicePolicy", std::string("hybrid"));
        patch["nLayers"] = clampInt(nLayers - 1, 2, 12);
    } else if (profile == "quality") {
        workerThreads_ = clampInt(payload.value("workerThreads", 4), 2, 32);
        workerProcesses_ = clampInt(payload.value("workerProcesses", 1), 1, 16);
        devicePolicy_ = payload.value("devicePolicy", std::string("gpu"));
        patch["nLayers"] = clampInt(nLayers + 1, 2, 12);
        patch["dModel"] = clampInt(dModel + 32, 64, 512);
    } else {
        workerThreads_ = clampInt(payload.value("workerThreads", 6), 2, 32);
        workerProcesses_ = clampInt(payload.value("workerProcesses", 1), 1, 16);
        devicePolicy_ = payload.value("devicePolicy", std::string("auto"));
    }

    useGpu_ = devicePolicy_ == "gpu" || devicePolicy_ == "hybrid";
    useNpu_ = devicePolicy_ == "npu" || devicePolicy_ == "hybrid";

    iteration_ += 1;
    lastIterAtMs_ = nowMs();
    return json{{"ok", true},
                {"result", json{{"profile", profile},
                                 {"perfPlan", json{{"workerProcesses", workerProcesses_}, {"workerThreads", workerThreads_}, {"devicePolicy", devicePolicy_}, {"useGpu", useGpu_}, {"useNpu", useNpu_}}},
                                 {"transformerPatch", patch}}}};
}

json OptimizerAutonomyManager::proposeGnnUpgrade(const json &payload, const json &transformerParams) {
    std::lock_guard<std::mutex> lock(mu_);
    std::string level = payload.value("level", std::string("v2"));
    json patch = json::object();
    patch["enableDynamicReasoning"] = true;
    if (level == "v3") {
        patch["simpleTokenThreshold"] = clampInt(transformerParams.value("simpleTokenThreshold", 10) + 2, 6, 48);
        patch["nLayers"] = clampInt(transformerParams.value("nLayers", 4) + 1, 2, 12);
    } else {
        patch["simpleTokenThreshold"] = clampInt(transformerParams.value("simpleTokenThreshold", 10) + 1, 6, 48);
    }
    iteration_ += 1;
    lastIterAtMs_ = nowMs();
    return json{{"ok", true}, {"result", json{{"upgrade", "gnn"}, {"level", level}, {"transformerPatch", patch}}}};
}

json OptimizerAutonomyManager::proposeTransformerUpgrade(const json &payload, const json &transformerParams) {
    std::lock_guard<std::mutex> lock(mu_);
    std::string arch = payload.value("arch", std::string("modern"));
    json patch = json::object();
    int nLayers = transformerParams.value("nLayers", 4);
    int dModel = transformerParams.value("dModel", 128);

    if (arch == "efficient") {
        patch["nLayers"] = clampInt(nLayers - 1, 2, 12);
        patch["dModel"] = clampInt(dModel - 16, 64, 512);
    } else if (arch == "reasoning") {
        patch["nLayers"] = clampInt(nLayers + 2, 2, 12);
        patch["dModel"] = clampInt(dModel + 32, 64, 512);
        patch["enableDynamicReasoning"] = true;
    } else {
        patch["nLayers"] = clampInt(nLayers + 1, 2, 12);
        patch["dModel"] = clampInt(dModel + 16, 64, 512);
    }

    iteration_ += 1;
    lastIterAtMs_ = nowMs();
    return json{{"ok", true}, {"result", json{{"upgrade", "transformer"}, {"arch", arch}, {"transformerPatch", patch}}}};
}

json OptimizerAutonomyManager::modernizeTransformer(const json &payload, const json &transformerParams) {
    std::lock_guard<std::mutex> lock(mu_);
    std::string profile = payload.value("profile", std::string("sota-balanced"));
    json patch = json::object();

    int nLayers = transformerParams.value("nLayers", 4);
    int dModel = transformerParams.value("dModel", 128);
    int nHeads = transformerParams.value("nHeads", 4);

    patch["enableMoE"] = true;
    patch["enableMLA"] = true;
    patch["enableCoefAttention"] = true;
    patch["enableHierEmbedding"] = true;
    patch["enableMultiTokenObjective"] = true;
    patch["enableCoTScaffold"] = true;
    patch["enableProgramSynthesis"] = true;
    patch["enableDynamicReasoning"] = true;
    patch["dynamicSampling"] = true;
    patch["useAlibi"] = true;
    patch["repetitionSegmented"] = true;

    if (profile == "sota-reasoning") {
        patch["nLayers"] = clampInt(nLayers + 2, 4, 12);
        patch["dModel"] = clampInt(dModel + 32, 128, 512);
        patch["nHeads"] = clampInt(nHeads + 2, 4, 16);
        patch["moeExperts"] = 8;
        patch["moeTopK"] = 2;
        patch["mlaRank"] = 16;
        patch["multiTokenHeads"] = 4;
        patch["cotSteps"] = 5;
        patch["draftTokens"] = 3;
        patch["windowClipTokens"] = 384;
        patch["attnChunkSize"] = 128;
    } else if (profile == "sota-efficient") {
        patch["nLayers"] = clampInt(nLayers, 3, 10);
        patch["dModel"] = clampInt(dModel, 96, 320);
        patch["nHeads"] = clampInt(nHeads, 4, 12);
        patch["moeExperts"] = 4;
        patch["moeTopK"] = 1;
        patch["mlaRank"] = 8;
        patch["multiTokenHeads"] = 2;
        patch["cotSteps"] = 3;
        patch["draftTokens"] = 2;
        patch["windowClipTokens"] = 256;
        patch["attnChunkSize"] = 64;
    } else {
        patch["nLayers"] = clampInt(nLayers + 1, 4, 12);
        patch["dModel"] = clampInt(dModel + 16, 128, 512);
        patch["nHeads"] = clampInt(nHeads + 1, 4, 16);
        patch["moeExperts"] = 6;
        patch["moeTopK"] = 2;
        patch["mlaRank"] = 12;
        patch["multiTokenHeads"] = 3;
        patch["cotSteps"] = 4;
        patch["draftTokens"] = 2;
        patch["windowClipTokens"] = 320;
        patch["attnChunkSize"] = 96;
    }

    iteration_ += 1;
    lastIterAtMs_ = nowMs();
    return json{{"ok", true},
                {"result", json{{"upgrade", "transformer-modern"},
                                 {"profile", profile},
                                 {"strategy", "moe+mla+coef-attention+hier-embedding+multi-token"},
                                 {"transformerPatch", patch}}}};
}

CognitionAutonomyManager::CognitionAutonomyManager()
    : promptComposer_(phoenix::prompt::SystemPrompt::arthurDefault(),
                      phoenix::prompt::MemoryPrompt::empty()),
      instinctEngine_(phoenix::instinct::InstinctEngine::defaultEngine()),
      addonManager_(addon::createDefaultAddons()) {
    // Default AGI executor: real tool dispatch (math/search/shell) + goal tracking.
    agiActionExecutor_ = [this](const phoenix::agi::AgiActionSpec &spec, const json &ctx) {
        return this->executeAgiAction(spec, ctx);
    };
    registerDefaultAgiActions();
    try {
        missionCtxTokens_ = phoenix::cfgOr<int>("mission.ctxSize", 4096);
        missionContextPack_ = phoenix::cfgOr<std::string>("mission.contextPack",
                                                          std::string("full_and_summary"));
        if (missionContextPack_ != "summary" && missionContextPack_ != "full_and_summary")
            missionContextPack_ = "full_and_summary";
        /* Workflow: GNN is an optional modifier on recent context; default ON
           so diffusion prior is available unless explicitly disabled. */
        missionIncludeGnnSummary_ = phoenix::cfgOr<bool>("mission.includeGnnSummary", true);
    } catch (...) {
    }
    try {
        nlohmann::json selfCfg;
        selfCfg["enabled"] = phoenix::cfgOr<bool>("selfMind.enabled", true);
        selfCfg["name"] = phoenix::cfgOr<std::string>("selfMind.name", std::string("self"));
        selfCfg["learningRate"] = phoenix::cfgOr<double>("selfMind.learningRate", 0.35);
        selfCfg["corpusPath"] = phoenix::cfgOr<std::string>("selfMind.corpusPath", std::string());
        selfCfg["learnFromLiveTurns"] = phoenix::cfgOr<bool>("selfMind.learnFromLiveTurns", false);
        selfCfg["holdoutEvery"] = phoenix::cfgOr<int>("selfMind.holdoutEvery", 4);
        selfMind_.configure(selfCfg);
    } catch (...) {
    }
    try {
        nlohmann::json unitCfg;
        unitCfg["enabled"] = phoenix::cfgOr<bool>("study.unitLearn.enabled", true);
        unitCfg["steps"] = phoenix::cfgOr<int>("study.unitLearn.steps", 3);
        unitCfg["dim"] = phoenix::cfgOr<int>("study.unitLearn.dim", 16);
        unitCfg["maxMerges"] = phoenix::cfgOr<int>("study.unitLearn.maxMerges", 32);
        nlohmann::json popCfg;
        const bool populationOn = phoenix::cfgOr<bool>("study.population.enabled", false);
        popCfg["enabled"] = populationOn;
        popCfg["maxPopulation"] = phoenix::cfgOr<int>("study.population.maxPopulation", 8);
        popCfg["mutationScale"] = phoenix::cfgOr<double>("study.population.mutationScale", 0.05);
        popCfg["tolerance"] = phoenix::cfgOr<double>("study.population.tolerance", 0.2);
        if (populationOn) popCfg["n"] = phoenix::cfgOr<int>("study.population.n", 4);
        /* v10.2 domain coupling: the layer must accept the 8-field state
           vector produced by study_population_features.hpp. */
        popCfg["inputDim"] = phoenix::cfgOr<int>("study.population.inputDim", 8);
        popCfg["hidden"] = phoenix::cfgOr<int>("study.population.hidden", 6);
        popCfg["outputDim"] = phoenix::cfgOr<int>("study.population.outputDim", 1);
        nlohmann::json expCfg;
        expCfg["enabled"] = phoenix::cfgOr<bool>("study.expert.enabled", false);
        expCfg["corpusPath"] = phoenix::cfgOr<std::string>(
            "study.expert.corpusPath", std::string("./runtime_store/datasets/study_expert/corpus.txt"));
        expCfg["weightsPath"] = phoenix::cfgOr<std::string>(
            "study.expert.weightsPath", std::string("./runtime_store/experts/study_tiny/weights.json"));
        expCfg["hidden"] = phoenix::cfgOr<int>("study.expert.hidden", 16);
        expCfg["vocab"] = phoenix::cfgOr<int>("study.expert.vocab", 32);
        expCfg["epochs"] = phoenix::cfgOr<int>("study.expert.epochs", 8);
        /* Cache the effective payload so importState() can replay it after
           restoring weights (see reapplyStudyConfig). */
        {
            std::lock_guard<std::mutex> lk(mu_);
            studyCfgCache_["unitLearn"] = unitCfg;
            studyCfgCache_["population"] = popCfg;
            studyCfgCache_["expert"] = expCfg;
            studyCfgCache_["selfMind"] = nlohmann::json{
                {"enabled", phoenix::cfgOr<bool>("selfMind.enabled", true)},
                {"name", phoenix::cfgOr<std::string>("selfMind.name", std::string("self"))}};
        }
        applyStudyConfigPayload(
            nlohmann::json{{"unitLearn", unitCfg},
                           {"population", popCfg},
                           {"expert", expCfg}},
            /*afterRestore=*/false);
    } catch (...) {
    }
}

CognitionAutonomyManager::~CognitionAutonomyManager() {
    /* never leave the heartbeat thread running */
    loopStop_.store(true, std::memory_order_release);
    phoenix::inference::requestAbort();
    if (loopThread_.joinable()) loopThread_.join();
    loopWatchdogStop_.store(true, std::memory_order_release);
    if (loopWatchdogThread_.joinable()) loopWatchdogThread_.join();
    /* v10.2: join the background trainer before the expert dies with us. */
    stopTrainingWorker();
    unregisterFromSafetyRegistry();
}

void CognitionAutonomyManager::retargetDefaultMissionLocked() {
    if (!defaultMissionId_.empty()) {
        auto it = missions_.find(defaultMissionId_);
        if (it != missions_.end() && it->second.active())
            return;
    }
    defaultMissionId_.clear();
    for (const auto &kv : missions_) {
        if (kv.second.active()) {
            defaultMissionId_ = kv.first;
            return;
        }
    }
}

void CognitionAutonomyManager::applyStudyConfigPayload(const json &cfg, bool afterRestore) {
    if (!cfg.is_object()) return;
    if (cfg.contains("expert") && cfg["expert"].is_object())
        tinyExpert_.configure(cfg["expert"]);
    if (cfg.contains("population") && cfg["population"].is_object()) {
        json p = cfg["population"];
        if (afterRestore) {
            /* keep the restored individuals: a size/dim change reseeds */
            p.erase("n");
            /* dims are re-applied: they are part of the feature contract and
               no longer reseed unless they really changed. */
        }
        population_.configure(p);
    }
    if (cfg.contains("unitLearn") && cfg["unitLearn"].is_object())
        unitLearner_.configure(cfg["unitLearn"]);
    if (cfg.contains("selfMind") && cfg["selfMind"].is_object())
        selfMind_.configure(cfg["selfMind"]);
}

/* Caller holds mu_ (only importState calls this). */
void CognitionAutonomyManager::reapplyStudyConfig() {
    /* The persisted state carries the learned parameters AND the enable
       switches of the era that wrote them.  importState therefore used to
       restore `enabled=false` over `study.expert.enabled=true`, so the expert
       stayed disabled no matter what the config said: every field-train
       opportunity reported expert=skipped and weights.json never advanced
       past the previous session.  Config wins for switches and paths; state
       wins for weights and counters. */
    json cfg = json::object();
    cfg["expert"] = json{
        {"enabled", phoenix::cfgOr<bool>("study.expert.enabled", false)},
        {"corpusPath",
         phoenix::cfgOr<std::string>(
             "study.expert.corpusPath",
             std::string("./runtime_store/datasets/study_expert/corpus.txt"))},
        {"weightsPath",
         phoenix::cfgOr<std::string>(
             "study.expert.weightsPath",
             std::string("./runtime_store/experts/study_tiny/weights.json"))},
        {"hidden", phoenix::cfgOr<int>("study.expert.hidden", 16)},
        {"vocab", phoenix::cfgOr<int>("study.expert.vocab", 32)},
        {"epochs", phoenix::cfgOr<int>("study.expert.epochs", 8)}};
    cfg["population"] = json{
        {"inputDim", phoenix::cfgOr<int>("study.population.inputDim", 8)},
        {"hidden", phoenix::cfgOr<int>("study.population.hidden", 6)},
        {"outputDim", phoenix::cfgOr<int>("study.population.outputDim", 1)},
        {"enabled", phoenix::cfgOr<bool>("study.population.enabled", false)},
        {"maxPopulation", phoenix::cfgOr<int>("study.population.maxPopulation", 8)},
        {"mutationScale",
         phoenix::cfgOr<double>("study.population.mutationScale", 0.05)},
        {"tolerance", phoenix::cfgOr<double>("study.population.tolerance", 0.2)}};
    cfg["unitLearn"] = json{
        {"enabled", phoenix::cfgOr<bool>("study.unitLearn.enabled", true)},
        {"steps", phoenix::cfgOr<int>("study.unitLearn.steps", 3)},
        {"dim", phoenix::cfgOr<int>("study.unitLearn.dim", 16)},
        {"maxMerges", phoenix::cfgOr<int>("study.unitLearn.maxMerges", 32)}};
    cfg["selfMind"] = json{
        {"enabled", phoenix::cfgOr<bool>("selfMind.enabled", true)},
        {"name", phoenix::cfgOr<std::string>("selfMind.name", std::string("self"))}};
    /* An explicit configureStudy() payload (what the gateway sends at startup)
       overrides the global config key by key. */
    if (studyCfgCache_.is_object()) {
        for (auto it = studyCfgCache_.begin(); it != studyCfgCache_.end(); ++it)
            cfg[it.key()] = it.value();
    }
    applyStudyConfigPayload(cfg, /*afterRestore=*/true);

}

/* Config wins for the behaviour switches; the state file only owns learned
   state.  Called at the END of importState(), after that state restore -
   applying these inside reapplyStudyConfig() was overwritten by the later
   agiEnabled_/missionEnabled_/subconsciousEnabled_ restores.
   Symptom it fixes: config/phoenix.json says agi.enabled=true and
   subconscious.enabled=true, yet the runtime reported both as off. */
void CognitionAutonomyManager::reapplyBehaviourSwitches() {
    agiEnabled_ = phoenix::cfgOr<bool>("agi.enabled", agiEnabled_);
    missionEnabled_ = phoenix::cfgOr<bool>("mission.enabled", missionEnabled_);
    const bool subOn =
        phoenix::cfgOr<bool>("subconscious.enabled", subconsciousEnabled_);
    if (subOn && !subconsciousEnabled_) {
        subconsciousEnabled_ = true;
        /* same activation the import path performs */
        subProfile_.applyTo(sensationEngine_);
        subProfile_.applyTo(instinctEngine_);
        subProfile_.applyTo(agiController_);
    } else if (!subOn) {
        subconsciousEnabled_ = false;
    }
}

json CognitionAutonomyManager::status() const {
    /* v10.2 latency: copy the manager-owned data under mu_, then build the
       response JSON (component status snapshots included) AFTER unlocking.
       Components expose read-only status() accessors with their own internal
       synchronisation; holding this manager mutex during their serialisation
       convoyed the HTTP threads behind long status calls. */
    std::vector<std::pair<std::string, json>> sessionsVec;
    json goals;
    json agiActions;
    json channels;
    bool enabled = false;
    bool backgroundEnabled = false;
    int iteration = 0;
    int observations = 0;
    int backgroundEvery = 0;
    double uncertaintyThreshold = 0.0;
    double reflectionThreshold = 0.0;
    std::int64_t lastIterAtMs = 0;
    std::string lastBenefitHarmBias;
    bool agiOn = false;
    bool subconsciousOn = false;
    size_t sessionsTracked = 0;
    size_t mixedModalInputSize = 0;
    size_t mixedModalOutputSize = 0;
    json lastExpertTrain = json::object();
    {
        std::lock_guard<std::mutex> lock(mu_);
        sessionsVec.reserve(sessions_.size());
        for (const auto &entry : sessions_)
            sessionsVec.emplace_back(entry.first, entry.second);
        goals = goals_;
        agiActions = agiActionRegistry_.toJson();
        channels = channelRegistry_.toJson();
        enabled = enabled_;
        backgroundEnabled = backgroundEnabled_;
        iteration = iteration_;
        observations = observations_;
        backgroundEvery = backgroundEvery_;
        uncertaintyThreshold = uncertaintyThreshold_;
        reflectionThreshold = reflectionThreshold_;
        lastIterAtMs = lastIterAtMs_;
        lastBenefitHarmBias = lastBenefitHarmBias_;
        agiOn = agiEnabled_;
        subconsciousOn = subconsciousEnabled_;
        sessionsTracked = sessions_.size();
        mixedModalInputSize = inputBuffer_.size();
        mixedModalOutputSize = outputQueue_.size();
        lastExpertTrain = lastExpertTrain_;
    }
    json sessions = json::array();
    for (const auto &entry : sessionsVec) {
        const json &record = entry.second;
        sessions.push_back(json{{"sessionId", entry.first},
                                {"shouldIterate", record.value("shouldIterate", false)},
                                {"priority", record.value("priority", 0.0)},
                                {"dominantHead", record.value("dominantHead", std::string())},
                                {"headCount", record.value("heads", json::array()).size()},
                                {"lastUncertainty", record.value("lastUncertainty", 0.0)},
                                {"lastVerifyScore", record.value("lastVerifyScore", 0.0)},
                                {"lastObservedAtMs", record.value("lastObservedAtMs", 0ll)}});
    }
    std::sort(sessions.begin(), sessions.end(), [](const json &a, const json &b) {
        return a.value("priority", 0.0) > b.value("priority", 0.0);
    });
    if (sessions.size() > 12) {
        sessions.erase(sessions.begin() + 12, sessions.end());
    }
    return json{{"ok", true},
                {"result", json{{"enabled", enabled},
                                {"backgroundEnabled", backgroundEnabled},
                                {"iteration", iteration},
                                {"observations", observations},
                                {"backgroundEvery", backgroundEvery},
                                {"uncertaintyThreshold", uncertaintyThreshold},
                                {"reflectionThreshold", reflectionThreshold},
                                {"lastIterAtMs", lastIterAtMs},
                                {"sessionsTracked", sessionsTracked},
                                {"sensations", sensationEngine_.toJson()},
                                {"instincts", instinctEngine_.toJson()},
                                {"lastBenefitHarmBias", lastBenefitHarmBias},
                                {"agi", agiOn ? agiController_.status() : json{{"enabled", false}}},
                                {"subconscious", subconsciousOn ? subProfile_.toJson() : json{{"enabled", false}}},
                                {"selfMind", selfMind_.status()},
                                {"study", json{{"unitLearn", unitLearner_.status()},
                                               {"population", population_.status()},
                                               {"expert", tinyExpert_.status()},
                                               {"expertTraining",
                                                json{{"busy", trainBusy_.load(std::memory_order_relaxed)},
                                                     {"jobsDone", trainJobsDone_.load(std::memory_order_relaxed)},
                                                     {"pending", trainingPending()},
                                                     {"last", lastExpertTrain}}}}},
                                {"agiActions", agiActions},
                                {"agiGoals", goals},
                                {"mixedModalInputSize", mixedModalInputSize},
                                {"mixedModalOutputSize", mixedModalOutputSize},
                                {"channels", channels},
                                {"trainableMemory",
                                 phoenix::memory::ScopedTrainableMemory::instance().status()},
                                {"sessions", sessions}}}};
}


void CognitionAutonomyManager::registerDefaultAgiActions() {
    // Four real capabilities: math, search, computer shell, goal advancement.
    // They use a fixed 4-D one-hot action embedding so the latent transition
    // model can learn distinct effects per tool.
    struct DefaultAction {
        std::string name;
        std::string category;
        std::string addonType;
        std::string description;
        size_t oneHotIndex;
    };
    const DefaultAction defaults[] = {
        {"math", "tool", "math", "Evaluate arithmetic expressions", 0},
        {"search", "tool", "search", "Retrieve indexed or online knowledge", 1},
        {"computer", "tool", "computer", "List or read files on the local computer", 2},
        {"goal_advance", "goal", "", "Push the current mission goal forward", 3},
        {"replicate", "replicate", "replicate",
         "Replicate: summon a successor instance (mutated genome, same goal)", 4},
        {"script", "tool", "script",
         "Run a .py file from the mission workspace sandbox", 2},
    };
    /* v10.1 symbolic tool is OPT-IN (`logic.enabled`, default false).
       It has not been through the research/evaluation gate yet: the engine
       was still failing its own backward-chaining cases and there is no
       evidence that a mission needs proofs, so the planner must not be able
       to select it by accident.  Turning it on is an explicit experiment. */
    const bool logicActionEnabled = [] {
      try {
        return phoenix::cfgOr<bool>("logic.enabled", false);
      } catch (...) {
        return false;
      }
    }();
    auto registerOne = [&](const DefaultAction &d) {
        if (agiActionRegistry_.find(d.name) != nullptr) return;  // idempotent
        phoenix::agi::AgiActionSpec spec;
        spec.name = d.name;
        spec.category = d.category;
        spec.addonType = d.addonType;
        spec.description = d.description;
        spec.embedding = oneHotEmbedding(d.oneHotIndex, 6);
        agiActionRegistry_.registerAction(std::move(spec));
    };
    for (const auto &d : defaults) registerOne(d);
    if (logicActionEnabled)
        registerOne({"logic", "tool", "logic",
                     "Answer a rule query (facts + rules + query) exactly", 5});
}

nlohmann::json CognitionAutonomyManager::executeAgiAction(
    const phoenix::agi::AgiActionSpec &spec, const json &context) {
    if (spec.category == "instinct") {
        return json{{"ok", true}, {"result", json{{"noop", true}, {"reason", "instinct verb"}}}};
    }

    if (spec.category == "goal") {
        const std::string goal = context.value("userPrompt", spec.description);
        /* executeAgiAction runs WITHOUT mu_ (both entry points release it:
           iterate() unlocks before the executor, executeAgiActionByName now
           copies the spec and releases).  Every branch that touches
           mu_-owned state therefore takes the lock itself. */
        std::lock_guard<std::mutex> lock(mu_);
        goals_.push_back(goal);
        if (goals_.size() > 1024) goals_.erase(goals_.begin());
        return json{{"ok", true},
                    {"result",
                     json{{"goal", spec.name}, {"description", goal}, {"goals", goals_}}}};
    }

    if (spec.category == "replicate" || spec.category == "summon") {
        /* v8.2: replicate = summon a Meeseeks-BOX TOOL.  The sub-task comes
           from context.userPrompt; empty/identical requests degrade to
           "assist with: <parent goal>" inside recordChild, so the parent
           can never hand its whole job to a child. */
        /* v8.x concurrent missions: replicate targets the mission from
           context.missionId (the gateway deliberator injects it), else the
           default (most recently assigned) mission. */
        /* v8.6 summon: category "summon" (action name "summon.<model>")
           spawns the box on a REGISTERED EXTERNAL MODEL instead of the base
           model.  The planner picks the action; the model itself is never
           taught a call syntax (framework adapts to the model, not vice
           versa).  The model name must exist in summon.models. */
        std::string summonModel;
        /* v10.2: this branch reads/writes mu_-owned state through
           missionByIdLocked / sessions_ / missionGenome_ / missionMutationRate_.
           iterate() calls the executor with mu_ RELEASED, so leaving the
           branch unlocked was a data race on missions_ and on the sessions_
           map (concurrent insert while the loop iterated it).  It only looked
           safe because executeAgiActionByName happened to hold mu_. */
        std::lock_guard<std::mutex> missionLock(mu_);
        if (spec.category == "summon") {
            summonModel = spec.name.size() > 7 ? spec.name.substr(7)
                                               : std::string();
            auto &reg = phoenix::summon::SummonRegistry::instance();
            if (summonModel.empty() || !reg.find(summonModel)) {
                return json{{"ok", false},
                            {"error", "summon model not registered: " +
                                          (summonModel.empty() ? std::string("<empty>")
                                                               : summonModel)}};
            }
        }
        const json ctx0 = context.is_object() ? context : json::object();
        phoenix::mission::MissionLifecycle *msn =
            missionByIdLocked(ctx0.value("missionId", std::string()));
        if (!missionEnabled_ || !msn || !msn->active()) {
            return json{{"ok", false}, {"error", "no active mission to replicate for"}};
        }
        try {
            /* json{} default-constructs to null; null.value() throws
               type_error.306 — treat non-objects as empty objects. */
            const json ctx = context.is_object() ? context : json::object();
            const std::string subgoal = ctx.value("userPrompt", std::string());
            /* parentId lets a HELPER BOX summon its own boxes (task tree);
               empty = spawned by the root mission.  Depth is capped only if
               the user configured mission.maxReplicaDepth > 0. */
            const std::string parentId = ctx.value("parentId", std::string());
            const auto childRec = msn->recordChild(missionGenome_,
                                                   missionMutationRate_, subgoal,
                                                   parentId, summonModel);
            const phoenix::mission::Mission snap = msn->mission();
            const std::string childId =
                "child-" + snap.id + "-" + std::to_string(msn->children().size());
            if (!summonModel.empty()) {
                /* The gateway deliberator resolves this box's workspace
                   scope to the external endpoint through the registry. */
                phoenix::summon::SummonRegistry::instance().setScopeModel(
                    snap.id + "/children/" + childRec.id, summonModel);
            }
            nlohmann::json childSession;
            childSession["sessionId"] = childId;
            childSession["observations"] = 1;
            childSession["seedMission"] = childRec.goal;
            childSession["lastObservedAtMs"] = nowMs();
            childSession["shouldIterate"] = true;
            childSession["missionGenome"] = childRec.genome.toJson();
            childSession["spawnedBy"] = summonModel.empty()
                                            ? "instance-replicate"
                                            : "instance-summon";
            childSession["parentBoxId"] = parentId;
            childSession["boxId"] = childRec.id;
            if (!summonModel.empty()) childSession["model"] = summonModel;
            sessions_[childId] = childSession;
            return json{{"ok", true},
                        {"result", json{{"replicated", true},
                                        {"childSessionId", childId},
                                        {"boxId", childRec.id},
                                        {"goal", childRec.goal},
                                        {"model", summonModel},
                                        {"parentGoal", snap.goal},
                                        {"genome", childRec.genome.toJson()},
                                        {"childrenCount", msn->children().size()},
                                        {"reply", "summoned helper box " + childRec.id +
                                                  (summonModel.empty()
                                                       ? std::string()
                                                       : " on model " + summonModel) +
                                                  " for: " + childRec.goal}}}};
        } catch (const std::runtime_error &e) {
            return json{{"ok", false}, {"error", e.what()}};
        }
    }

    if (spec.category == "mcp") {
        /* MCP tool: dispatch through the running server session.
           v10.2 race fix (RaceSentinel Phase 2 target): mcpActionMap_ is
           written under mu_ (configureMcp: clear/insert) but this read used to
           run with no lock while mission threads call executeAgiAction from
           iterate() with mu_ RELEASED.  Copy the target under a short lock and
           call the network tool OUTSIDE it - holding mu_ across an MCP call
           would serialise every mission tick. */
        std::string mcpServer;
        std::string mcpTool;
        {
            std::lock_guard<std::mutex> lock(mu_);
#ifdef PHOENIX_RACE_SENTINEL
            /* Phase-2 annotation: this scope is protected by mu_ (the same
               guard configureMcp() uses for the writes). */
            race_sentinel::ShadowZone rs_zone_mcp_read(
                "CognitionAutonomyManager::mu_");
#endif
            auto it = mcpActionMap_.find(spec.name);
            if (it == mcpActionMap_.end()) {
                return json{{"ok", false},
                            {"error", "mcp action not registered: " + spec.name}};
            }
            mcpServer = it->second.first;
            mcpTool = it->second.second;
        }
        nlohmann::json args = nlohmann::json::object();
        if (context.contains("mcpArguments") && context["mcpArguments"].is_object()) {
            args = context["mcpArguments"];
        }
        nlohmann::json out = mcpManager_.callTool(mcpServer, mcpTool, args);
        /* flatten MCP text content into a reply for the prompt pipeline */
        std::string reply;
        if (out.contains("content") && out["content"].is_array()) {
            for (const auto &c : out["content"]) {
                if (c.is_object() && c.value("type", "") == "text") {
                    if (!reply.empty()) reply += "\n";
                    reply += c.value("text", std::string());
                }
            }
        }
        return json{{"ok", out.value("ok", false)},
                    {"result", json{{"server", mcpServer},
                                    {"tool", mcpTool},
                                    {"reply", reply},
                                    {"mcp", out}}}};
    }

    /* script is an AGI tool but not a builtin Addon. File IO / run
       go through the mission workspace sandbox — the same path the
       deliberator uses. Without this, iterate() picking "script"
       always returned "tool not handled". */
    if (spec.category == "tool" &&
        (spec.addonType == "script" || spec.name == "script")) {
        const json ctx = context.is_object() ? context : json::object();
        const std::string mid = ctx.value("missionId", std::string());
        const std::string root = phoenix::resolveConfig<std::string>(
            "mission.workspaceDir",
            std::string("./runtime_store/mission_workspace"),
            "AI_MISSION_WORKSPACE");
        std::string path = ctx.value("path", std::string());
        if (path.empty())
            path = ctx.value("userPrompt", std::string());
        if (path.empty())
            return json{{"ok", false}, {"error", "script path empty"}};
        return phoenix::mission::workspaceExecute(
            root, mid,
            json{{"action", "run"}, {"path", path}});
    }

    if (spec.category != "tool" || !addonManager_) {
        return json{{"ok", false}, {"error", "no executor for category " + spec.category}};
    }

    /* v10.1 symbolic tool.  Kept out of the addon manager: it needs no
       plugin mount, has no network side effects, and must stay exact. */
    if (spec.addonType == "logic") {
        json req = context;
        if (context.contains("arguments") && context["arguments"].is_object())
            req = context["arguments"];
        else if (context.contains("logic") && context["logic"].is_object())
            req = context["logic"];
        const json r = phoenix::logic::runJson(req);
        const bool ok = r.value("ok", false);
        const std::string reply =
            ok ? json{{"solutions", r.value("solutions", json::array())}}.dump()
               : (std::string("logic error: ") +
                  r.value("error", std::string("failed")));
        return json{{"ok", ok},
                    {"reply", reply},
                    {"result",
                     json{{"addon", "logic"},
                          {"name", spec.name},
                          {"reply", reply},
                          {"meta", r},
                          {"extraTokens", 0}}}};
    }

    std::string userPrompt = context.value("userPrompt", std::string());
    std::string text = userPrompt;
    if (spec.addonType == "search" && !text.empty() &&
        (text.front() == '{' || text.find("\"action\"") != std::string::npos)) {
        /* malformed tool routing: never send raw JSON to the search addon */
        text.clear();
    }
    if (spec.addonType == "math" && !text.empty() && text.find("math:") != 0 && text.find("calc:") != 0) {
        text = "math: " + text;
    } else if (spec.addonType == "search" && !text.empty() && text.find("search:") != 0) {
        text = "search: " + text;
    } else if (spec.addonType == "computer" && !text.empty() && text.find("computer:") != 0 &&
               text.find("shell:") != 0) {
        text = "computer: " + text;
    }

    json payload = context;
    if (!spec.addonType.empty()) payload["__addonType"] = spec.addonType;
    if (spec.addonType == "search") {
      if (!payload.contains("searchOptions") ||
          !payload["searchOptions"].is_object())
        payload["searchOptions"] = json::object();
      if (!payload["searchOptions"].contains("allowWeb"))
        payload["searchOptions"]["allowWeb"] = true;
      payload["searchOptions"]["preferIndex"] = false;
    }

    addon::AddonResult res = addonManager_->run(text, payload);
    if (!res.handled) {
        return json{{"ok", false}, {"error", "tool not handled: " + spec.addonType}};
    }

    json out = json{{"ok", true},
                    {"reply", res.reply},
                    {"result",
                     json{{"addon", res.meta.value("addon", spec.addonType)},
                          {"name", spec.name},
                          {"reply", res.reply},
                          {"meta", res.meta},
                          {"extraTokens", res.extraTokens}}}};
    return out;
}

json CognitionAutonomyManager::observe(const json &payload, const json &worldState) {
    std::unique_lock<std::mutex> lock(mu_);
    enabled_ = payload.value("enabled", enabled_);
    backgroundEnabled_ = payload.value("backgroundEnabled", backgroundEnabled_);
    backgroundEvery_ = clampInt(payload.value("backgroundEvery", backgroundEvery_), 1, 128);
    uncertaintyThreshold_ = clampDouble(payload.value("uncertaintyThreshold", uncertaintyThreshold_), 0.0, 1.0);
    reflectionThreshold_ = clampDouble(payload.value("reflectionThreshold", reflectionThreshold_), 0.0, 1.0);

    /* v7.0 primal sensation / mixed-modal I/O ingestion */
    if (payload.contains("sensation") && payload["sensation"].is_object()) {
        sensationEngine_.add(phoenix::primal::PrimalSensation::fromJson(payload["sensation"]));
    }
    /* v7.0 autonomous evolution: turn the world model's uncertainty into a
       real epistemic signal.  With agi.enabled, every observation ingests a
       Novelty sensation scaled by the reported uncertainty, so the TD(0)
       reward (the benefit-harm netUtility) reflects genuine environment
       dynamics instead of staying neutral in text-only loops. */
    if (agiEnabled_ && payload.contains("worldUncertainty") &&
        payload["worldUncertainty"].is_number()) {
        phoenix::primal::PrimalSensation nov;
        nov.type = phoenix::primal::SensationType::Novelty;
        nov.intensity = std::clamp(payload["worldUncertainty"].get<float>(), 0.0f, 1.0f);
        nov.valence = 0.2f;  // novelty is mildly attractive (exploration drive)
        /* v8.x context isolation: tag the epistemic signal with the
           observing context (chat session / mission id). */
        nov.source = payload.value("contextTag", std::string("chat")) + ":novelty";
        nov.timestampMs = static_cast<uint64_t>(nowMs());
        sensationEngine_.add(nov);
    }
    if (payload.contains("mixedModalPacket") && payload["mixedModalPacket"].is_object()) {
        auto packet = phoenix::io::MixedModalPacket::fromJson(payload["mixedModalPacket"]);
        inputBuffer_.push(packet);
        if (!packet.source.empty()) {
            channelRegistry_.registerSource(packet.source, packet.mimeType);
        }
    }

    std::string sessionId = trimLocal(payload.value("sessionId", std::string()));
    if (sessionId.empty() && worldState.is_object()) {
        sessionId = trimLocal(worldState.value("sessionId", std::string()));
    }
    if (sessionId.empty()) {
        lock.unlock();
        return status();
    }
    auto obsScope = phoenix::memory::memoryScopeFromPayload(payload);
    if (obsScope.id == "anonymous")
        obsScope = phoenix::memory::parseMemoryScope(sessionId);
    phoenix::memory::MemoryScopeGuard obsGuard(obsScope);

    json reasoningAgenda = payload.value("reasoningAgenda", json::object());
    json responsePlan = payload.value("responsePlan", json::object());
    double uncertainty = payload.value("worldUncertainty", reasoningAgenda.value("uncertainty", 0.0));
    bool reflectionSuggested = payload.value("worldReflectionSuggested", reasoningAgenda.value("shouldReflect", false));
    double verifyScore = payload.value("verifyScore", 0.0);
    if (verifyScore <= 0.0 && payload.contains("verify") && payload["verify"].is_object()) {
        verifyScore = payload["verify"].value("score", 0.0);
    }
    const std::string recordKey = obsScope.key();
    if (recordKey != sessionId) {
        auto oldIt = sessions_.find(sessionId);
        if (oldIt != sessions_.end() && sessions_.find(recordKey) == sessions_.end()) {
            sessions_[recordKey] = std::move(oldIt->second);
            sessions_.erase(oldIt);
        }
    }
    auto &record = sessions_[recordKey];
    if (!record.is_object()) {
        record = json::object();
    }
    record["memoryScope"] = recordKey;
    const int previousObservations = record.value("observations", 0);
    const double previousAverageUncertainty = record.value("avgUncertainty", uncertainty);

    record["sessionId"] = sessionId;
    record["observations"] = previousObservations + 1;
    observations_ += 1;
    record["lastObservedAtMs"] = nowMs();
    record["lastUncertainty"] = uncertainty;
    record["avgUncertainty"] = ((previousAverageUncertainty * previousObservations) + uncertainty) /
                                std::max(1, previousObservations + 1);
    record["lastVerifyScore"] = verifyScore;
    record["reflectionSuggested"] = reflectionSuggested;
    record["worldEvidenceCount"] = worldState.is_object()
                                      ? worldState.value("evidenceCount",
                                                         worldState.value("recentEvidence", json::array()).size())
                                      : 0;
    if (reasoningAgenda.is_object()) {
        record["lastAgenda"] = reasoningAgenda;
    }
    if (responsePlan.is_object()) {
        record["lastResponsePlan"] = responsePlan;
    }

    std::vector<std::string> subgoals;
    std::unordered_set<std::string> subgoalSeen;
    const auto questions = collectStrings(reasoningAgenda.value("openQuestions", json::array()), 4);
    const auto hypotheses = collectStrings(reasoningAgenda.value("hypotheses", json::array()), 4);
    const auto contradictions = collectStrings(reasoningAgenda.value("contradictions", json::array()), 4);
    const auto simulationTargets = collectStrings(responsePlan.value("simulationTargets", json::array()), 4);
    const auto critiqueChecklist = collectStrings(responsePlan.value("critiqueChecklist", json::array()), 4);
    const std::string nextStep = trimLocal(reasoningAgenda.value("nextStep", std::string()));
    const std::string goalFrame = trimLocal(responsePlan.value("goalFrame", std::string()));
    const double revisionBudget = clampDouble(responsePlan.value("revisionBudget", uncertainty), 0.0, 1.0);
    json mobilityPlan = responsePlan.value(
        "mobilityPlan", worldState.is_object() ? worldState.value("mobilityPlan", json::object()) : json::object());

    std::vector<std::string> mobilitySimulationTargets;
    std::vector<std::string> mobilityWaypoints;
    std::string mobilityGoal;
    std::string mobilitySpeedPolicy;
    if (mobilityPlan.is_object()) {
        mobilityGoal = trimLocal(mobilityPlan.value("strategicGoal", std::string()));
        if (mobilityPlan.contains("bigBrain") && mobilityPlan["bigBrain"].is_object()) {
            mobilitySimulationTargets = collectStrings(mobilityPlan["bigBrain"].value("simulationTargets", json::array()), 4);
            mobilityWaypoints = collectStrings(mobilityPlan["bigBrain"].value("routeWaypoints", json::array()), 4);
        }
        if (mobilityPlan.contains("littleBrain") && mobilityPlan["littleBrain"].is_object()) {
            mobilitySpeedPolicy = trimLocal(mobilityPlan["littleBrain"].value("speedPolicy", std::string()));
        }
    }

    if (!goalFrame.empty()) {
        appendUniqueString(subgoals, subgoalSeen, goalFrame, 6, 120);
    }
    if (!nextStep.empty()) {
        appendUniqueString(subgoals, subgoalSeen, nextStep, 6, 120);
    }
    if (!mobilityGoal.empty()) {
        appendUniqueString(subgoals, subgoalSeen, "ground-route goal: " + mobilityGoal, 6, 120);
    }
    for (const auto &waypoint : mobilityWaypoints) {
        appendUniqueString(subgoals, subgoalSeen, "route waypoint: " + waypoint, 6, 120);
    }
    for (const auto &question : questions) {
        appendUniqueString(subgoals, subgoalSeen, "resolve question: " + question, 6, 120);
    }

    std::vector<std::string> hypothesisBacklog;
    std::unordered_set<std::string> backlogSeen;
    for (const auto &item : hypotheses) {
        appendUniqueString(hypothesisBacklog, backlogSeen, item, 6, 120);
    }
    for (const auto &item : contradictions) {
        appendUniqueString(hypothesisBacklog, backlogSeen, "check contradiction: " + item, 6, 120);
    }

    std::vector<std::string> reflectionTasks;
    std::unordered_set<std::string> reflectionSeen;
    if (reflectionSuggested) {
        appendUniqueString(reflectionTasks,
                           reflectionSeen,
                           "reflect on: " + reasoningAgenda.value("reflectionReason", std::string("uncertainty is high")),
                           6,
                           120);
    }
    if (verifyScore > 0.0 && verifyScore < reflectionThreshold_) {
        appendUniqueString(reflectionTasks,
                           reflectionSeen,
                           "repair low-verify answer sections before the next response",
                           6,
                           120);
    }
    for (const auto &item : critiqueChecklist) {
        appendUniqueString(reflectionTasks, reflectionSeen, item, 6, 120);
    }
    if (!mobilitySpeedPolicy.empty()) {
        appendUniqueString(reflectionTasks,
                           reflectionSeen,
                           "check rover stability policy: " + mobilitySpeedPolicy,
                           6,
                           120);
    }
    std::vector<std::string> combinedSimulationTargets = simulationTargets;
    std::unordered_set<std::string> combinedSimulationSeen;
    for (const auto &item : combinedSimulationTargets) {
        combinedSimulationSeen.insert(lowerLocal(item));
    }
    for (const auto &item : mobilitySimulationTargets) {
        appendUniqueString(combinedSimulationTargets, combinedSimulationSeen, item, 8, 120);
    }

    const double verifySignal = verifyScore > 0.0 ? clampDouble(1.0 - verifyScore, 0.0, 1.0) : 0.0;
    const double basePriority = clampDouble(std::max({uncertainty,
                                                      revisionBudget,
                                                      reflectionSuggested ? 0.7 : 0.0,
                                                      verifySignal}),
                                            0.0,
                                            1.0);

    std::vector<json> heads;
    auto addHead = [&](const std::string &name,
                       int priority,
                       double weight,
                       const std::string &trigger,
                       const std::vector<std::string> &focus,
                       const std::vector<std::string> &queuedActions,
                       const std::vector<std::string> &triggerEvents) {
        if (focus.empty() && queuedActions.empty() && triggerEvents.empty()) {
            return;
        }
        heads.push_back(buildCognitionHead(name, priority, weight, trigger, focus, queuedActions, triggerEvents));
    };

    {
        std::vector<std::string> evidenceFocus;
        std::unordered_set<std::string> focusSeen;
        for (const auto &item : questions) {
            appendUniqueString(evidenceFocus, focusSeen, item, 6, 120);
        }
        if (uncertainty >= uncertaintyThreshold_) {
            appendUniqueString(evidenceFocus, focusSeen, "collect missing world evidence under high uncertainty", 6, 120);
        }
        std::vector<std::string> evidenceEvents;
        std::unordered_set<std::string> eventSeen;
        if (uncertainty >= uncertaintyThreshold_) {
            appendUniqueString(evidenceEvents, eventSeen, "high-uncertainty", 6, 48);
        }
        if (!questions.empty()) {
            appendUniqueString(evidenceEvents, eventSeen, "open-questions", 6, 48);
        }
        addHead("evidence",
                uncertainty >= uncertaintyThreshold_ ? 88 : 68,
                std::max(uncertainty, 0.25 + (questions.empty() ? 0.0 : 0.12)),
                uncertainty >= uncertaintyThreshold_ ? "high-uncertainty" : "open-questions",
                evidenceFocus,
                (uncertainty >= uncertaintyThreshold_ || !questions.empty()) ? std::vector<std::string>{"collect-evidence"} : std::vector<std::string>{},
                evidenceEvents);
    }

    {
        std::vector<std::string> goalEvents;
        std::unordered_set<std::string> eventSeen;
        if (!goalFrame.empty()) {
            appendUniqueString(goalEvents, eventSeen, "goal-frame", 6, 48);
        }
        if (!nextStep.empty()) {
            appendUniqueString(goalEvents, eventSeen, "next-step", 6, 48);
        }
        if (!mobilityGoal.empty()) {
            appendUniqueString(goalEvents, eventSeen, "mobility-goal", 6, 48);
        }
        addHead("goal",
                74 + static_cast<int>(std::min<std::size_t>(4, subgoals.size())),
                clampDouble(0.32 + (revisionBudget * 0.38) + (subgoals.empty() ? 0.0 : 0.16), 0.0, 1.0),
                !nextStep.empty() ? "next-step" : "goal-frame",
                subgoals,
                subgoals.empty() ? std::vector<std::string>{} : std::vector<std::string>{"stabilize-subgoals"},
                goalEvents);
    }

    {
        std::vector<std::string> hypothesisEvents;
        std::unordered_set<std::string> eventSeen;
        if (!contradictions.empty()) {
            appendUniqueString(hypothesisEvents, eventSeen, "contradiction-present", 6, 48);
        }
        if (!hypotheses.empty()) {
            appendUniqueString(hypothesisEvents, eventSeen, "hypothesis-refresh", 6, 48);
        }
        if (verifySignal > 0.0) {
            appendUniqueString(hypothesisEvents, eventSeen, "low-verify", 6, 48);
        }
        addHead("hypothesis",
                contradictions.empty() ? 78 : 86,
                clampDouble(std::max({0.28, uncertainty * 0.72, verifySignal}), 0.0, 1.0),
                !contradictions.empty() ? "contradiction-present" : "hypothesis-refresh",
                hypothesisBacklog,
                hypothesisBacklog.empty() ? std::vector<std::string>{} : std::vector<std::string>{"refresh-hypotheses"},
                hypothesisEvents);
    }

    {
        std::vector<std::string> reflectionEvents;
        std::unordered_set<std::string> eventSeen;
        if (reflectionSuggested) {
            appendUniqueString(reflectionEvents, eventSeen, "reflection-suggested", 6, 48);
        }
        if (verifySignal > 0.0 && verifyScore < reflectionThreshold_) {
            appendUniqueString(reflectionEvents, eventSeen, "low-verify", 6, 48);
        }
        addHead("reflection",
                reflectionSuggested ? 84 : 76,
                clampDouble(std::max({0.25, reflectionSuggested ? 0.72 : 0.0, verifySignal}), 0.0, 1.0),
                reflectionSuggested ? "reflection-suggested" : "critique-checklist",
                reflectionTasks,
                reflectionTasks.empty() ? std::vector<std::string>{} : std::vector<std::string>{"run-reflection"},
                reflectionEvents);
    }

    {
        std::vector<std::string> simulationEvents;
        std::unordered_set<std::string> eventSeen;
        if (!simulationTargets.empty()) {
            appendUniqueString(simulationEvents, eventSeen, "simulation-requested", 6, 48);
        }
        if (!mobilitySimulationTargets.empty()) {
            appendUniqueString(simulationEvents, eventSeen, "mobility-simulation", 6, 48);
        }
        addHead("simulation",
                72 + static_cast<int>(std::min<std::size_t>(6, combinedSimulationTargets.size())),
                clampDouble(0.30 + (revisionBudget * 0.35) + (combinedSimulationTargets.empty() ? 0.0 : 0.18), 0.0, 1.0),
                "simulation-requested",
                combinedSimulationTargets,
                combinedSimulationTargets.empty() ? std::vector<std::string>{} : std::vector<std::string>{"run-simulation"},
                simulationEvents);
    }

    {
        std::vector<std::string> mobilityFocus;
        std::unordered_set<std::string> focusSeen;
        if (!mobilityGoal.empty()) {
            appendUniqueString(mobilityFocus, focusSeen, mobilityGoal, 6, 120);
        }
        for (const auto &waypoint : mobilityWaypoints) {
            appendUniqueString(mobilityFocus, focusSeen, waypoint, 6, 120);
        }
        if (!mobilitySpeedPolicy.empty()) {
            appendUniqueString(mobilityFocus, focusSeen, "speed policy: " + mobilitySpeedPolicy, 6, 120);
        }
        std::vector<std::string> mobilityEvents;
        std::unordered_set<std::string> eventSeen;
        if (!mobilityGoal.empty() || !mobilityWaypoints.empty()) {
            appendUniqueString(mobilityEvents, eventSeen, "mobility-plan-present", 6, 48);
        }
        std::vector<std::string> mobilityActions;
        if (!mobilityWaypoints.empty() || !mobilityGoal.empty()) {
            mobilityActions.push_back("plan-ground-route");
        }
        if (!mobilitySpeedPolicy.empty()) {
            mobilityActions.push_back("stabilize-locomotion");
        }
        addHead("mobility",
                80,
                clampDouble(0.42 + (revisionBudget * 0.22) + ((mobilityGoal.empty() && mobilityWaypoints.empty()) ? 0.0 : 0.16),
                            0.0,
                            1.0),
                "mobility-plan-present",
                mobilityFocus,
                mobilityActions,
                mobilityEvents);
    }

    sortCognitionHeads(heads);

    json headArray = json::array();
    std::vector<std::string> actionQueue;
    std::unordered_set<std::string> actionSeen;
    std::vector<std::string> eventQueue;
    std::unordered_set<std::string> eventSeen;
    for (const auto &head : heads) {
        headArray.push_back(head);
        for (const auto &queuedAction : collectStrings(head.value("queuedActions", json::array()), 4)) {
            appendUniqueString(actionQueue, actionSeen, queuedAction, 8, 48);
        }
        for (const auto &triggerEvent : collectStrings(head.value("triggerEvents", json::array()), 8)) {
            appendUniqueString(eventQueue, eventSeen, triggerEvent, 12, 48);
        }
    }

    const double headDrivenPriority = heads.empty() ? 0.0 : cognitionHeadScore(heads.front());
    const double priority = clampDouble(std::max(basePriority, headDrivenPriority), 0.0, 1.0);
    bool shouldIterate = enabled_ && backgroundEnabled_ && (priority >= 0.45 || !actionQueue.empty());

    record["subgoals"] = toJsonArray(subgoals);
    record["hypothesisBacklog"] = toJsonArray(hypothesisBacklog);
    record["simulationRequests"] = toJsonArray(combinedSimulationTargets);
    record["reflectionTasks"] = toJsonArray(reflectionTasks);
    record["actionQueue"] = toJsonArray(actionQueue);
    record["eventQueue"] = toJsonArray(eventQueue);
    record["heads"] = headArray;
    record["dominantHead"] = heads.empty() ? std::string() : heads.front().value("name", std::string());
    if (mobilityPlan.is_object() && !mobilityPlan.empty()) {
        record["mobilityPlan"] = mobilityPlan;
    }
    record["priority"] = priority;
    record["shouldIterate"] = shouldIterate;

    return json{{"ok", true},
                {"result", json{{"sessionId", sessionId},
                                 {"shouldIterate", shouldIterate},
                                 {"priority", priority},
                                 {"dominantHead", record.value("dominantHead", std::string())},
                                 {"heads", record["heads"]},
                                 {"eventQueue", record["eventQueue"]},
                                 {"subgoals", record["subgoals"]},
                                 {"hypothesisBacklog", record["hypothesisBacklog"]},
                                 {"simulationRequests", record["simulationRequests"]},
                                 {"reflectionTasks", record["reflectionTasks"]},
                                 {"actionQueue", record["actionQueue"]},
                                 {"mobilityPlan", record.value("mobilityPlan", json::object())},
                                 {"lastUncertainty", uncertainty},
                                 {"lastVerifyScore", verifyScore}}}};
}

json CognitionAutonomyManager::iterate(const json &payload, const json &worldState) {
    std::unique_lock<std::mutex> lock(mu_);
    if (phoenix::safety::EmergencyStop::instance().latched()) {
        lock.unlock();
        return json{{"ok", false}, {"error", "emergency stop engaged: iterate rejected"}};
    }
    enabled_ = payload.value("enabled", enabled_);
    backgroundEnabled_ = payload.value("backgroundEnabled", backgroundEnabled_);
    backgroundEvery_ = clampInt(payload.value("backgroundEvery", backgroundEvery_), 1, 128);
    uncertaintyThreshold_ = clampDouble(payload.value("uncertaintyThreshold", uncertaintyThreshold_), 0.0, 1.0);
    reflectionThreshold_ = clampDouble(payload.value("reflectionThreshold", reflectionThreshold_), 0.0, 1.0);
    if (!enabled_) {
        lock.unlock();
        return status();
    }

    std::string requestedSessionId = trimLocal(payload.value("sessionId", std::string()));
    if (requestedSessionId.empty() && worldState.is_object()) {
        requestedSessionId = trimLocal(worldState.value("sessionId", std::string()));
    }

    auto iterMemScope = phoenix::memory::memoryScopeFromPayload(payload);
    if (iterMemScope.id == "anonymous" && requestedSessionId.empty()) {
        /* loopRun with no session must not train chat:anonymous or the
           first leftover shouldIterate session (that is how a Helios
           goal leaked into an unrelated chat).  Bind the current
           running mission; if none, the heartbeat bucket only. */
        std::string mid;
        if (missionEnabled_) {
            for (const auto &kv : missions_) {
                if (!kv.second.active())
                    continue;
                mid = kv.first;
                break;
            }
        }
        if (!mid.empty())
            iterMemScope = phoenix::memory::makeMissionScope(mid);
        else
            iterMemScope = phoenix::memory::makeChatScope("__autonomy_heartbeat__");
    } else if (iterMemScope.id == "anonymous" && !requestedSessionId.empty()) {
        iterMemScope = phoenix::memory::parseMemoryScope(requestedSessionId);
    }
    phoenix::memory::MemoryScopeGuard iterScopeGuard(iterMemScope);

    std::vector<std::string> targetSessions;
    if (!requestedSessionId.empty()) {
        targetSessions.push_back(iterMemScope.key());
        if (iterMemScope.key() != requestedSessionId)
            targetSessions.push_back(requestedSessionId);
    } else {
        targetSessions.push_back(iterMemScope.key());
        if (iterMemScope.id != iterMemScope.key())
            targetSessions.push_back(iterMemScope.id);
        if (iterMemScope.kind == phoenix::memory::MemoryKind::Mission) {
            const std::string prefixed = std::string("mission:") + iterMemScope.id;
            if (prefixed != iterMemScope.key())
                targetSessions.push_back(prefixed);
        }
    }

    if (targetSessions.empty()) {
        return json{{"ok", true},
                    {"result", json{{"iteration", iteration_},
                                     {"sessions", json::array()},
                                     {"worldEvidence", json::array()},
                                     {"runtimeFeaturePatch", json::object()}}}};
    }

    json sessions = json::array();
    json worldEvidence = json::array();
    json runtimeFeaturePatch = json::object();
    if (payload.value("suggestRuntimePatch", true)) {
        runtimeFeaturePatch["reasoningPlannerEnabled"] = true;
        runtimeFeaturePatch["reasoningCriticEnabled"] = true;
        runtimeFeaturePatch["cognitionAutonomyEnabled"] = true;
    }

    for (const auto &sessionId : targetSessions) {
        auto it = sessions_.find(sessionId);
        if (it == sessions_.end() || !it->second.is_object()) {
            continue;
        }
        auto &record = it->second;
        const auto actions = collectStrings(record.value("actionQueue", json::array()), 8);
        const auto subgoals = collectStrings(record.value("subgoals", json::array()), 6);
        const auto simulationRequests = collectStrings(record.value("simulationRequests", json::array()), 6);
        const auto reflectionTasks = collectStrings(record.value("reflectionTasks", json::array()), 6);
        const auto hypothesisBacklog = collectStrings(record.value("hypothesisBacklog", json::array()), 6);
        std::vector<json> orderedHeads;
        if (record.contains("heads") && record["heads"].is_array()) {
            for (const auto &head : record["heads"]) {
                if (head.is_object()) {
                    orderedHeads.push_back(head);
                }
            }
        }
        sortCognitionHeads(orderedHeads);
        json scheduledHeads = json::array();
        for (const auto &head : orderedHeads) {
            scheduledHeads.push_back(json{{"name", head.value("name", std::string())},
                                          {"priority", head.value("priority", 0)},
                                          {"weight", head.value("weight", 0.0)},
                                          {"score", cognitionHeadScore(head)},
                                          {"trigger", head.value("trigger", std::string())},
                                          {"triggerEvents", head.value("triggerEvents", json::array())},
                                          {"queuedActions", head.value("queuedActions", json::array())}});
        }
        json mobilityPlan = record.value("mobilityPlan", json::object());
        record["mobilityPlan"] = mobilityPlan;

        sessions.push_back(json{{"sessionId", sessionId},
                                {"priority", record.value("priority", 0.0)},
                                {"dominantHead", record.value("dominantHead", std::string())},
                                {"scheduledHeads", scheduledHeads},
                                {"actionQueue", record.value("actionQueue", json::array())},
                                {"subgoals", record.value("subgoals", json::array())},
                                {"hypothesisBacklog", record.value("hypothesisBacklog", json::array())}});

        auto findHead = [&](const std::string &name) -> json {
            for (const auto &head : orderedHeads) {
                if (head.value("name", std::string()) == name) {
                    return head;
                }
            }
            return json::object();
        };

        auto pushEvidence = [&](const std::string &kind, const std::string &summary, const json &head) {
            json metadata{{"source", "gateway/cognition/autonomy"},
                          {"kind", kind},
                          {"priority", record.value("priority", 0.0)}};
            if (head.is_object() && !head.empty()) {
                metadata["head"] = head.value("name", std::string());
                metadata["headPriority"] = head.value("priority", 0);
                metadata["headWeight"] = head.value("weight", 0.0);
                metadata["headScore"] = cognitionHeadScore(head);
                metadata["trigger"] = head.value("trigger", std::string());
                metadata["triggerEvents"] = head.value("triggerEvents", json::array());
            }
            worldEvidence.push_back(json{{"sessionId", sessionId},
                                         {"modality", "cognition"},
                                         {"graphSummary", summary},
                                         {"metadata", metadata}});
        };

        if (!subgoals.empty()) {
            pushEvidence("subgoals", "cognition_subgoals: " + joinStringsLocal(subgoals, " || "), findHead("goal"));
        }
        if (!hypothesisBacklog.empty()) {
            pushEvidence("hypotheses", "cognition_hypotheses: " + joinStringsLocal(hypothesisBacklog, " || "), findHead("hypothesis"));
        }
        if (!simulationRequests.empty()) {
            pushEvidence("simulation", "cognition_simulation: " + joinStringsLocal(simulationRequests, " || "), findHead("simulation"));
        }
        if (!reflectionTasks.empty()) {
            pushEvidence("reflection", "cognition_reflection: " + joinStringsLocal(reflectionTasks, " || "), findHead("reflection"));
        }
        if (mobilityPlan.is_object() && !mobilityPlan.empty()) {
            std::string mobilitySummary = mobilityPlan.value("strategicGoal", std::string("ground-route planning active"));
            if (mobilityPlan.contains("bigBrain") && mobilityPlan["bigBrain"].is_object()) {
                const std::string routePolicy = mobilityPlan["bigBrain"].value("routePolicy", std::string());
                if (!routePolicy.empty()) {
                    mobilitySummary += mobilitySummary.empty() ? routePolicy : std::string(" | ") + routePolicy;
                }
            }
            if (mobilityPlan.contains("littleBrain") && mobilityPlan["littleBrain"].is_object()) {
                const std::string speedPolicy = mobilityPlan["littleBrain"].value("speedPolicy", std::string());
                if (!speedPolicy.empty()) {
                    mobilitySummary += mobilitySummary.empty() ? speedPolicy : std::string(" | ") + speedPolicy;
                }
            }
            json mobilityHead = findHead("mobility");
            json mobilityMetadata{{"source", "gateway/cognition/autonomy"},
                                  {"kind", "mobility"},
                                  {"priority", record.value("priority", 0.0)},
                                  {"mobilityPlan", mobilityPlan}};
            if (mobilityHead.is_object() && !mobilityHead.empty()) {
                mobilityMetadata["head"] = mobilityHead.value("name", std::string());
                mobilityMetadata["headPriority"] = mobilityHead.value("priority", 0);
                mobilityMetadata["headWeight"] = mobilityHead.value("weight", 0.0);
                mobilityMetadata["headScore"] = cognitionHeadScore(mobilityHead);
                mobilityMetadata["trigger"] = mobilityHead.value("trigger", std::string());
                mobilityMetadata["triggerEvents"] = mobilityHead.value("triggerEvents", json::array());
            }
            worldEvidence.push_back(json{{"sessionId", sessionId},
                                         {"modality", "cognition"},
                                         {"graphSummary", "cognition_mobility: " + mobilitySummary},
                                         {"metadata", mobilityMetadata}});
        }

        record["iteration"] = record.value("iteration", 0) + 1;
        record["lastIterAtMs"] = nowMs();
        record["shouldIterate"] = false;
        record["lastActionQueue"] = toJsonArray(actions);
        record["lastScheduledHeads"] = scheduledHeads;
    }

    /* v7.0 sensation hygiene: decay every sensation FIRST (opponent-process
       decay, half-life per subconscious tuning or the engine default 300 s).
       Without this call sensations only accumulate: a completed mission would
       leave its Pain forever, pinning valence at -1. */
    float dtSec = 1.0f;
    if (lastIterAtMs_ > 0) {
        dtSec = static_cast<float>(std::max<int64_t>(0, nowMs() - lastIterAtMs_)) / 1000.0f;
        if (dtSec <= 0.0f) dtSec = 1.0f;
    }
    sensationEngine_.decayAuto(dtSec);

    /* v7.0 mission layer: an active mission exerts time-increasing pain
       (allostatic urgency; total pain = g * T^2 / 2).  add() REFRESHES the
       single (pain, "mission-pressure") signal instead of stacking, so the
       allostatic cost IS p(t).  Pain ends when the mission is judged
       complete; decayAuto above then releases it along the half-life. */
    if (missionEnabled_) {
        /* v8.x concurrent missions: EVERY running task injects its own
           pressure, tagged with its mission id so contexts never mix
           (activeFor filters by the context prefix; no ':' = global). */
        for (const auto &kv : missions_) {
            const float pressure = kv.second.pressureNow();
            if (pressure <= 0.0f) continue;
            phoenix::primal::PrimalSensation pain;
            pain.type = phoenix::primal::SensationType::Pain;
            pain.intensity = std::clamp(pressure, 0.0f, 1.0f);
            pain.valence = -1.0f;  // maximal harm valence
            pain.source = "mission:" + kv.first + ":pressure";
            pain.timestampMs = static_cast<uint64_t>(nowMs());
            sensationEngine_.add(pain);
        }
        /* v7.0 replication: the instance REPLICATES FREELY - there is no
           fixed trigger here.  "replicate" is a planner action (see
           registerDefaultAgiActions / executeAgiAction); the instance itself
           chooses when to summon a successor, and the successor is another
           instance working the same goal.  No hand-off: before the goal
           completes, pressure only grows and this instance keeps going. */
    }

    /* v8.x context isolation: each context evaluates ONLY its own
       sensations (plus globals).  Mission pain stays out of chat mood and
       chat signals stay out of mission appraisal; the shared cross-context
       layers (AGI learner / graph / experience) are unaffected. */
    std::string ctxTag = payload.value("contextTag", std::string());
    if (ctxTag.empty() && iterMemScope.valid() && iterMemScope.id != "anonymous")
        ctxTag = iterMemScope.key();
    const auto activeSens = sensationEngine_.activeFor(ctxTag);
    /* v7.0 instinct / benefit-harm evaluation and prompt split update */
    instinctEngine_.update(activeSens, dtSec);
    auto bh = instinctEngine_.evaluate(activeSens);

    /* v7.0 affect signal: export the emotion operation weight vector as a
       numeric matrix rather than an explicit action word or emotional label. */
    std::string driveWeights = json(bh.driveVector).dump();
    lastBenefitHarmBias_ = driveWeights;  /* process mirror of the latest tick */
    /* Per-scope copy: A's appraisal must not overwrite the bias B reads back.
       Guarded setter takes bucket.fieldMu.  The old direct hot() assignment
       was a pre-existing data race with concurrent readers/writers of the
       same bucket (fixed 2026-11-20; the race sentinel field probe fired on
       it once under load). */
    try {
        phoenix::memory::ScopedTrainableMemory::instance()
            .setLastBenefitHarmBias(iterMemScope, driveWeights);
    } catch (...) {
    }

    phoenix::prompt::MemoryPrompt memory;
    memory.driveVector = bh.driveVector;
    memory.emotionTensor = phoenix::instinct::InstinctEngine::driveToEmotion(bh);
    if (subconsciousEnabled_) {
        /* Temperament: shift the appraisal toward the baseline PAD disposition. */
        memory.emotionTensor = subProfile_.applyTemperament(memory.emotionTensor);
    }
    memory.inferenceOptions = memory.emotionTensor.inferenceOptions();
    memory.benefitHarmBias = bh.recommendedAction;  // human-readable action label
    /* v7.0 active inference / MPC.  Three parts per iteration:
       1. observe the previous real transition (zPrev, aPrev, zNow) so the
          forward model learns online (metacognition / episodic memory);
       2. re-plan over the receding horizon; once the model has at least one
          real transition it overrides the instinct argmax (cold-start guard);
       3. record the chosen action for the next transition. */
    nlohmann::json agiPlanJson = nlohmann::json::object();
    if (agiEnabled_) {
        auto &scopeHot = phoenix::memory::ScopedTrainableMemory::instance().hot(
            iterMemScope);
        auto &scopeLatent = scopeHot.agiLatent;
        auto &scopeLastAct = scopeHot.lastAgiAction;
        auto &scopeAgi = phoenix::memory::ScopedTrainableMemory::instance().agiFor(
            iterMemScope, agiController_);
        const size_t dim = scopeAgi.model().dim();
        const std::vector<float> zNow =
            phoenix::multimodal::projectToDimension(bh.driveVector, dim, 0x41474955U);
        const bool havePrev = !scopeLatent.empty() && !scopeLastAct.empty();
        if (havePrev) {
            std::vector<float> aPrev;
            for (const auto &act : scopeAgi.actions()) {
                if (act.name == scopeLastAct) { aPrev = act.embedding; break; }
            }
            /* Self-evolution stays inside this MemoryScope.  A Helios
               observeRewarded must not retune the ops / chat forward model. */
            double stepAlpha = agiAlpha_;
            if (ctxTag.rfind("mission:", 0) == 0) {
                std::string missionId = ctxTag.substr(8);
                const auto slash = missionId.find('/');
                if (slash != std::string::npos)
                    missionId = missionId.substr(0, slash);
                auto missionIt = missions_.find(missionId);
                if (missionIt != missions_.end() &&
                    missionIt->second.evolutionEnabled()) {
                    stepAlpha = std::clamp(
                        static_cast<double>(
                            missionIt->second.genome().learningRate),
                        0.001, 0.5);
                }
            }
            const double agiSurprise = scopeAgi.observeRewarded(
                scopeLatent, aPrev, zNow, static_cast<double>(bh.netUtility),
                0.01f, stepAlpha, agiGamma_);
            /* Metacognitive loop: the forward-model prediction error becomes a
               Novelty primal sensation, so Curiosity/Exploration receive a real
               epistemic signal instead of a hard-coded match. */
            const float feedGain = subconsciousEnabled_ ? subProfile_.anticipatoryGain : 1.0f;
            if (agiSurprise > 1e-4 && feedGain > 0.0f) {
                phoenix::primal::PrimalSensation nov;
                nov.type = phoenix::primal::SensationType::Novelty;
                nov.intensity = std::clamp(static_cast<float>(std::min(1.0, agiSurprise * feedGain)), 0.0f, 1.0f);
                nov.valence = 0.2f;  // novelty is mildly attractive (exploration drive)
                nov.source = ctxTag.empty()
                                 ? "agi-forward-model-surprise"
                                 : ctxTag + ":surprise";
                nov.timestampMs = static_cast<uint64_t>(nowMs());
                sensationEngine_.add(nov);
            }
        }
        scopeLatent = zNow;
        /* Only SEED the preference head once; TD learning owns it afterwards. */
        scopeAgi.bootstrapPreferences(zNow);
        /* Allostasis: with a subconscious profile the intrinsic cost is the
           homeostatic deviation (Σ gain·|intensity−setpoint|); otherwise the
           legacy arousal proxy.  Context-scoped: another goal's Pain must not
           inflate THIS scope's drive cost. */
        const double driveCost = subconsciousEnabled_
            ? static_cast<double>(sensationEngine_.homeostaticCostFor(ctxTag))
            : static_cast<double>(sensationEngine_.netArousalFor(ctxTag));
        /* Adaptive exploration (VDBE-style): amplify the epistemic term when
           the environment is getting predictable, damp it when chaotic. */
        const double epistW = agiEpistW_ * (agiAdaptiveExploration_
            ? scopeAgi.explorationMultiplier() : 1.0);
        const auto plan = scopeAgi.plan(scopeLatent, driveCost, agiPragW_, agiIntrinW_, epistW);
        /* Periodic consolidation: replay episodic memory to refine the forward
           model and the value function (sleep-like). */
        if (agiConsolidateEvery_ > 0 && scopeAgi.episodeCount() > 0 &&
            scopeAgi.episodeCount() % agiConsolidateEvery_ == 0) {
            scopeAgi.consolidate(64, agiAlpha_ * 0.4, agiGamma_);
        }
        json executionResult = nullptr;
        if (plan.bestAction >= 0 && plan.bestAction < static_cast<int>(scopeAgi.actions().size())) {
            scopeLastAct = scopeAgi.actions()[static_cast<size_t>(plan.bestAction)].name;
            lastAgiAction_ = scopeLastAct;
            if (scopeAgi.episodeCount() >= 1) {
                memory.benefitHarmBias = scopeLastAct;
            }
            /* Execute real capabilities chosen by the planner (tools / goals),
               not just inject the verb into the prompt. */
            const auto *spec = agiActionRegistry_.find(scopeLastAct);
            bool draftStillShort = false;
            if (missionEnabled_ && payload.contains("missionId")) {
                auto *msn = missionByIdLocked(
                    payload.value("missionId", std::string()));
                if (msn && msn->active()) {
                    const auto &body = msn->mission().deliverable;
                    if (body.size() < 1200 ||
                        phoenix::mission::looksLikeOnesJunk(body) ||
                        phoenix::mission::looksLikeRewriteInstructionEcho(body))
                        draftStillShort = true;
                }
            }
            if (spec && spec->category != "instinct" && agiActionExecutor_ &&
                !draftStillShort) {
                json execCtx;
                execCtx["userPrompt"] = payload.value("userPrompt", json(std::string()));
                if (payload.contains("graphContext")) execCtx["graphContext"] = payload["graphContext"];
                if (payload.contains("missionId"))
                  execCtx["missionId"] = payload["missionId"];
                /* Never hold mu_ across a tool/llama call. After the first
                   file-edit, iterate used the draft as userPrompt and a
                   synchronous executor could pin the heartbeat for the
                   rest of the mission hour. */
                lock.unlock();
                try {
                    executionResult = agiActionExecutor_(*spec, execCtx);
                } catch (...) {
                    executionResult = json{{"ok", false}, {"error", "executor"}};
                }
                lock.lock();
            }
        }
        agiPlanJson = json{{"bestAction", scopeLastAct},
                           {"bestActionIndex", plan.bestAction},
                           {"efe", plan.efe.toJson()},
                           {"driveCost", driveCost},
                           {"episodes", scopeAgi.episodeCount()},
                           {"surpriseEma", scopeAgi.surpriseEma()},
                           {"explorationMultiplier", scopeAgi.explorationMultiplier()},
                           {"execution", executionResult}};
    }
    if (memory.benefitHarmBias.empty())
        memory.benefitHarmBias = memory.emotionTensor.modulationHint();
    memory.summary = "Benefit=" + std::to_string(bh.benefitScore) +
                     " Harm=" + std::to_string(bh.harmScore) +
                     " Net=" + std::to_string(bh.netUtility);
    promptComposer_.setMemory(memory);

    std::string composedPrompt;
    std::string cognitionModulation;
    /* drain human interjections: delivered once, on the next tick/turn OF THE
       SAME SCOPE.  Tagged entries wait for their own context; untagged
       (legacy) entries are global and drain on any tick. */
    std::vector<std::string> consumedInterjections;
    {
        const std::string myKey = iterMemScope.key();
        std::vector<Interjection> kept;
        kept.reserve(interjections_.size());
        for (const auto &inj : interjections_) {
            if (inj.scopeKey.empty() || inj.scopeKey == myKey)
                consumedInterjections.push_back(inj.text);
            else
                kept.push_back(inj);
        }
        interjections_.swap(kept);
    }
    std::string userText;
    if (payload.contains("userPrompt") && payload["userPrompt"].is_string()) {
        userText = payload["userPrompt"].get<std::string>();
    }
    if (userText.empty() && !consumedInterjections.empty()) {
        userText = consumedInterjections.back();
    }
    const bool chatScope =
        iterMemScope.kind == phoenix::memory::MemoryKind::Chat;
    if (!userText.empty()) {
        if (chatScope) {
            /* Causal string is the user text. Affect stays in sampling. */
            composedPrompt = phoenix::emotion::chatCausalText(userText);
        } else {
            composedPrompt = promptComposer_.compose(userText, true);
            cognitionModulation = promptComposer_.modulationHint();
        }
    }
    /* Inner thought is not an answer and is not written into composedPrompt.
       A question in userText does not steer the thought. The tick only
       updates SelfMind; the affect blend below reads the tick JSON. */
    nlohmann::json selfMindInfo = nlohmann::json{{"enabled", false}};
    if (selfMind_.enabled()) {
        if (selfMind_.learnFromLiveTurns() && !userText.empty() &&
            userText.size() <= 400 && !payload.contains("missionId")) {
            selfMind_.observeUtterance("human", userText);
        }
        selfMindInfo = selfMind_.tickThought(nlohmann::json::object());
    }
    /* Unit learning is a side channel. Thoughts and unit rows stay out of
       composedPrompt. Population runs only when that layer is enabled and
       this call carries an explicit goal. */
    nlohmann::json studyLearn = nlohmann::json{{"enabled", unitLearner_.enabled()},
                                               {"writesCausalString", false}};
    if (unitLearner_.enabled() && !userText.empty()) {
        try {
            const std::string slice = userText.size() > 512 ? userText.substr(0, 512) : userText;
            const auto learned = unitLearner_.learnEpisode(slice);
            studyLearn = unitLearner_.sideChannel(learned);
        } catch (...) {
            studyLearn = nlohmann::json{{"enabled", true},
                                        {"ok", false},
                                        {"writesCausalString", false}};
        }
    }
    nlohmann::json populationInfo = nlohmann::json{{"enabled", population_.enabled()},
                                                   {"ran", false}};
    if (population_.enabled() && payload.contains("populationGoal") &&
        payload["populationGoal"].is_object()) {
        populationInfo = population_.runGoal(payload["populationGoal"]);
    }
    if (selfMindInfo.value("spontaneous", false)) {
        const std::string action = selfMindInfo.value("action", std::string());
        const std::string scope = ctxTag.empty() ? iterMemScope.key() : ctxTag;
        const auto felt = phoenix::instinct::sensationFromThought(action, scope);
        if (felt.intensity > 0.0f)
            sensationEngine_.add(felt);
        memory.emotionTensor = phoenix::emotion::blendThoughtAffect(
            memory.emotionTensor, action, 0.22f);
    }
    /* v10.1: the chat affect is a signal/matrix transform (the appraisal/Unit
       path), not a word layer; the user text is a session key only. */
    memory.driveVector = phoenix::emotion::tensorToDrive(memory.emotionTensor);
    memory.inferenceOptions = chatScope
        ? phoenix::emotion::mapChatSampling(memory.emotionTensor)
        : memory.emotionTensor.inferenceOptions();
    promptComposer_.setMemory(memory);
    if (!consumedInterjections.empty()) {
        std::string injBlock = "[human interjections]";
        for (const auto &s : consumedInterjections) injBlock += "\n- " + s;
        if (!cognitionModulation.empty()) cognitionModulation += "\n";
        cognitionModulation += injBlock;
    }

    auto outbound = outputQueue_.drain(0);
    nlohmann::json mixedModalOutputs = nlohmann::json::array();
    for (const auto &p : outbound) mixedModalOutputs.push_back(p.toJson());

    iteration_ += 1;
    lastIterAtMs_ = nowMs();
    nlohmann::json missionInfo = nlohmann::json::object();
    if (missionEnabled_) {
        /* v8.x concurrent missions: the iterate status carries EVERY mission
           (each with its own pressure/state/goal/children). */
        nlohmann::json list = nlohmann::json::array();
        for (const auto &kv : missions_) {
            list.push_back(
                json{{"id", kv.first},
                     {"active", kv.second.active()},
                     {"pressure", kv.second.pressureNow()},
                     {"state", static_cast<int>(kv.second.mission().state)},
                     {"goal", kv.second.mission().goal},
                     {"children", kv.second.stats().value("children", json::array())}});
        }
        missionInfo = json{{"enabled", true},
                           {"missions", list},
                           {"defaultMissionId", defaultMissionId_}};
        /* legacy single-mission fields for default task (old readers/tests) */
        if (!defaultMissionId_.empty()) {
            auto dit = missions_.find(defaultMissionId_);
            if (dit != missions_.end()) {
                missionInfo["active"] = dit->second.active();
                missionInfo["pressure"] = dit->second.pressureNow();
                missionInfo["goal"] = dit->second.mission().goal;
            } else {
                missionInfo["active"] = false;
                missionInfo["pressure"] = 0.0;
                missionInfo["goal"] = std::string();
            }
        } else {
            missionInfo["active"] = false;
            missionInfo["pressure"] = 0.0;
            missionInfo["goal"] = std::string();
        }
    }
    return json{{"ok", true},
                {"result", json{{"iteration", iteration_},
                                 {"sessions", sessions},
                                 {"scheduledHeads", sessions.empty() ? json::array() : sessions.front().value("scheduledHeads", json::array())},
                                 {"worldEvidence", worldEvidence},
                                 {"runtimeFeaturePatch", runtimeFeaturePatch},
                                 {"benefitHarm", bh.toJson()},
                                 {"emotionTensor", memory.emotionTensor.toJson()},
                                 {"driveVector", memory.driveVector},
                                 {"inferenceOptions", memory.inferenceOptions},
                                 {"cognitionModulation", cognitionModulation},
                                 {"mixedModalOutputs", mixedModalOutputs},
                                 {"composedPrompt", composedPrompt},
                                 {"agiPlan", agiPlanJson},
                                 {"memoryScope", iterMemScope.key()},
                                 {"mission", missionInfo},
                                 {"interjectionsConsumed", consumedInterjections.size()},
                                 {"selfMind", selfMindInfo},
                                 {"studyLearn", studyLearn},
                                 {"population", populationInfo}}}};
}

json CognitionAutonomyManager::session(const std::string &sessionId) const {
    std::lock_guard<std::mutex> lock(mu_);
    const std::string trimmedSessionId = trimLocal(sessionId);
    auto it = sessions_.find(trimmedSessionId);
    if (it == sessions_.end()) {
        return json{{"ok", false}, {"error", "session not found"}};
    }
    return json{{"ok", true}, {"result", it->second}};
}

json CognitionAutonomyManager::exportState() const {
    std::lock_guard<std::mutex> lock(mu_);
    json sessions = json::object();
    for (const auto &entry : sessions_) {
        sessions[entry.first] = entry.second;
    }
    return json{{"schemaVersion", 2},
                {"schemaTag", "v10.1"},
                {"enabled", enabled_},
                {"backgroundEnabled", backgroundEnabled_},
                {"iteration", iteration_},
                {"observations", observations_},
                {"sessions", sessions},
                /* long-term evolution: everything the agent LEARNS */
                {"agiEnabled", agiEnabled_},
                {"agi", agiController_.toJson()},
                {"agiLatentState", agiLatentState_},
                {"lastAgiAction", lastAgiAction_},
                {"sensations", sensationEngine_.toJson()},
                {"defaultMissionId", defaultMissionId_},
                {"missions", [&]() {
                    /* v10.1 bounded artifact: persist every RUNNING mission and
                       only the most recent finished ones.  Without this the map
                       grew to thousands (a multi-MB state file) and every tick
                       paid for the history.  Pruning is in the SNAPSHOT only;
                       live missions are untouched. */
                    nlohmann::json arr = nlohmann::json::array();
                    std::vector<std::pair<std::string, nlohmann::json>> done;
                    for (const auto &kv : missions_) {
                        auto snap = kv.second.toJson();
                        if (kv.second.active()) {
                            arr.push_back(nlohmann::json{{"id", kv.first},
                                                         {"state", snap}});
                        } else {
                            done.emplace_back(kv.first, std::move(snap));
                        }
                    }
                    constexpr size_t kKeepFinished = 64;
                    const size_t start =
                        done.size() > kKeepFinished ? done.size() - kKeepFinished : 0;
                    for (size_t i = start; i < done.size(); ++i) {
                        arr.push_back(nlohmann::json{{"id", done[i].first},
                                                     {"state", done[i].second}});
                    }
                    return arr;
                }()},
                /* legacy single-mission key: default mission for old readers */
                {"mission", [&]() {
                    if (defaultMissionId_.empty()) return nlohmann::json::object();
                    auto mit = missions_.find(defaultMissionId_);
                    return mit == missions_.end() ? nlohmann::json::object()
                                                  : mit->second.toJson();
                }()},
                {"missionEnabled", missionEnabled_},
                {"missionGenome", missionGenome_.toJson()},
                {"goals", goals_},
                {"subconsciousEnabled", subconsciousEnabled_},
                {"subconscious", subProfile_.toJson()},
                {"selfMindEnabled", selfMind_.enabled()},
                {"selfMind", selfMind_.toJson()},
                {"studyUnitLearn", unitLearner_.toJson()},
                {"studyPopulation", population_.toJson()},
                {"studyExpert", tinyExpert_.toJson()}};
}

json CognitionAutonomyManager::importState(const json &state) {
    std::lock_guard<std::mutex> lock(mu_);
    if (!state.is_object()) {
        return json{{"ok", false}, {"error", "state must be an object"}};
    }
    /* v10.1 artifact contract: the state file carries a schema version so an
       architecture change never silently invalidates learned state.  Missing
       version = legacy v10.0 file (still accepted; unknown fields ignored by
       the tolerant per-key readers below).  A FUTURE version is accepted too,
       because every field read is defaulted - the worst case is that new
       fields are ignored, never that the old training is discarded. */
    const int schemaVersion = state.value("schemaVersion", 0);
    if (schemaVersion > 2) {
        std::cerr << "[autonomy-state] newer schemaVersion " << schemaVersion
                  << " (this build is 2); reading the fields it knows"
                  << std::endl;
    }
    if (!state.contains("sessions") || !state["sessions"].is_object()) {
        return json{{"ok", false}, {"error", "state.sessions object required"}};
    }

    enabled_ = state.value("enabled", enabled_);
    backgroundEnabled_ = state.value("backgroundEnabled", backgroundEnabled_);
    iteration_ = std::max(0, state.value("iteration", iteration_));
    observations_ = std::max(0, state.value("observations", observations_));

    /* long-term evolution restoration */
    if (state.contains("agi") && state["agi"].is_object()) {
        agiController_ = phoenix::agi::ActiveInferenceController::fromJson(state["agi"]);
    }
    if (state.contains("agiLatentState") && state["agiLatentState"].is_array()) {
        agiLatentState_.clear();
        for (const auto &v : state["agiLatentState"]) agiLatentState_.push_back(v.get<float>());
    }
    lastAgiAction_ = state.value("lastAgiAction", std::string());
    agiEnabled_ = state.value("agiEnabled", agiEnabled_);
    if (state.contains("sensations") && state["sensations"].is_object()) {
        sensationEngine_ = phoenix::primal::PrimalSensationEngine::fromJson(state["sensations"]);
    }
    /* v8.x concurrent missions: restore the map.  New format = "missions"
       array [{id, state}]; legacy "mission" object migrates as the default. */
    if (state.contains("missions") && state["missions"].is_array()) {
        for (const auto &m : state["missions"]) {
            if (!m.is_object()) continue;
            const std::string id = m.value("id", std::string());
            if (id.empty()) continue;
            auto it = missions_.find(id);
            if (it == missions_.end()) it = missions_.try_emplace(id).first;
            if (m.contains("state") && m["state"].is_object()) it->second.fromJson(m["state"]);
        }
        /* v10.1: the persisted artifact is already pruned (running + the last
           64 finished).  Also prune this live map on import so a long history
           file from an older build cannot re-inflate memory. */
        {
            std::vector<std::string> finished;
            for (const auto &kv : missions_) {
                if (!kv.second.active()) finished.push_back(kv.first);
            }
            constexpr size_t kKeep = 64;
            if (finished.size() > kKeep) {
                const size_t drop = finished.size() - kKeep;
                for (size_t i = 0; i < drop; ++i) missions_.erase(finished[i]);
            }
        }
        defaultMissionId_ = state.value("defaultMissionId", defaultMissionId_);
        retargetDefaultMissionLocked();
    } else if (state.contains("mission") && state["mission"].is_object()) {
        const auto &mj = state["mission"];
        std::string id = mj.value("id", std::string());
        if (id.empty()) id = "mission-restored";
        auto it = missions_.find(id);
        if (it == missions_.end()) it = missions_.try_emplace(id).first;
        it->second.fromJson(mj);
        defaultMissionId_ = id;
        retargetDefaultMissionLocked();
    }
    missionEnabled_ = state.value("missionEnabled", missionEnabled_);
    if (state.contains("missionGenome") && state["missionGenome"].is_object()) {
        missionGenome_ = phoenix::mission::MissionGenome::fromJson(state["missionGenome"]);
    }
    /* Restored records: apply the same retention markComplete uses.  A
       mission that was already completed when the process stopped must
       still adopt the strictly faster finished child, and the manager's
       genome/learning rate must follow it.  Without this the restored
       mission kept evolutionEnabled=false and the recorded elite was
       never adopted. */
    if (missionEvolutionEnabled_ && !missions_.empty()) {
        for (auto &kv : missions_) {
            kv.second.setEvolutionEnabled(true);
            kv.second.retainFinishedGenome();
            if (kv.first == defaultMissionId_) {
                missionGenome_ = kv.second.genome();
                agiAlpha_ = std::clamp(
                    static_cast<double>(missionGenome_.learningRate), 0.001, 0.5);
            }
        }
    }
    if (state.contains("goals") && state["goals"].is_array()) {
        goals_.clear();
        for (const auto &g : state["goals"])
            if (g.is_string()) goals_.push_back(g.get<std::string>());
    }
    if (state.contains("selfMind") && state["selfMind"].is_object()) {
        selfMind_.fromJson(state["selfMind"]);
    }
    if (state.contains("studyUnitLearn") && state["studyUnitLearn"].is_object()) {
        unitLearner_.fromJson(state["studyUnitLearn"]);
    }
    if (state.contains("studyPopulation") && state["studyPopulation"].is_object()) {
        population_.fromJson(state["studyPopulation"]);
    }
    if (state.contains("studyExpert") && state["studyExpert"].is_object()) {
        tinyExpert_.fromJson(state["studyExpert"]);
    }
    /* Restored weights must not restore the old enable switches. */
    reapplyStudyConfig();
    subconsciousEnabled_ = state.value("subconsciousEnabled", subconsciousEnabled_);
    if (state.contains("subconscious") && state["subconscious"].is_object()) {
        subProfile_ = phoenix::subconscious::SubconsciousProfile::fromJson(state["subconscious"]);
        if (subconsciousEnabled_) {
            subProfile_.applyTo(sensationEngine_);
            subProfile_.applyTo(instinctEngine_);
            subProfile_.applyTo(agiController_);
        }
    }

    sessions_.clear();
    std::size_t sessionsLoaded = 0;
    for (const auto &entry : state["sessions"].items()) {
        const std::string sessionId = trimLocal(entry.key());
        if (sessionId.empty() || !entry.value().is_object()) {
            continue;
        }
        auto record = entry.value();
        record["sessionId"] = sessionId;
        sessions_[sessionId] = std::move(record);
        sessionsLoaded += 1;
    }

    /* Last word on the behaviour switches (see the method comment): the
       state restore above already ran, so config wins here. */
    reapplyBehaviourSwitches();

    return json{{"ok", true},
                {"result", json{{"sessionsLoaded", sessionsLoaded},
                                 {"iteration", iteration_},
                                 {"observations", observations_}}}};
}

json CognitionAutonomyManager::ingestSensation(const json &payload) {
    std::lock_guard<std::mutex> lock(mu_);
    phoenix::primal::PrimalSensation s = phoenix::primal::PrimalSensation::fromJson(payload);
    sensationEngine_.add(s);
    return json{{"ok", true}, {"result", s.toJson()}};
}

json CognitionAutonomyManager::evaluateInstincts() {
    std::lock_guard<std::mutex> lock(mu_);
    instinctEngine_.update(sensationEngine_.active(), 1.0f);
    auto bh = instinctEngine_.evaluate(sensationEngine_.active());
    return json{{"ok", true}, {"result", bh.toJson()}};
}

/* v8.x unified pipeline: the SAME pre-processing stage the chat path runs,
   but scoped to one context (mission:<id> / chat:<session>).  The mission
   deliberator uses this BEFORE building the GNN outline and calling the
   main inference, so every instance follows the user-defined workflow:
   tokenizer -> memory/emotion pre-processing -> GNN -> inference ->
   detokenizer -> keep the final layer state -> repeat. */
json CognitionAutonomyManager::evaluateInstinctsFor(const std::string &contextTag) {
    std::lock_guard<std::mutex> lock(mu_);
    const auto activeSens = sensationEngine_.activeFor(contextTag);
    instinctEngine_.update(activeSens, 1.0f);
    auto bh = instinctEngine_.evaluate(activeSens);
    auto emotionTensor = phoenix::instinct::InstinctEngine::driveToEmotion(bh);
    if (subconsciousEnabled_)
        emotionTensor = subProfile_.applyTemperament(emotionTensor);
    return json{{"ok", true},
                {"result", json{{"benefitHarm", bh.toJson()},
                                {"emotionTensor", emotionTensor.toJson()},
                                {"inferenceOptions",
                                 emotionTensor.inferenceOptions()},
                                {"modulationHint",
                                 emotionTensor.modulationHint()}}}};
}

float CognitionAutonomyManager::missionPressureFor(const std::string &missionId) {
    std::lock_guard<std::mutex> lock(mu_);
    phoenix::mission::MissionLifecycle *msn = missionByIdLocked(missionId);
    return msn ? msn->pressureNow() : 0.0f;
}

/* scope is "<missionId>" for the root worker or
   "<missionId>/children/<childId>" for a helper box.  The box's own
   genome is returned, which is what makes a child's heritable per-tick
   budget take effect before it is ever selected as a parent. */
json CognitionAutonomyManager::missionGenomeFor(const std::string &scope) {
    std::string id = scope;
    std::string child;
    const auto slash = id.find("/children/");
    if (slash != std::string::npos) {
        child = id.substr(slash + 10);
        id = id.substr(0, slash);
    }
    if (!child.empty()) {
        const auto end = child.find('/');
        if (end != std::string::npos) child = child.substr(0, end);
    }
    std::lock_guard<std::mutex> lock(mu_);
    phoenix::mission::MissionLifecycle *msn = missionByIdLocked(id);
    if (!msn) return json::object();
    if (child.empty()) return msn->genome().toJson();
    for (const auto &box : msn->children()) {
        if (box.id == child) return box.genome.toJson();
    }
    return json::object();
}

json CognitionAutonomyManager::configureAgi(const json &payload) {
    std::lock_guard<std::mutex> lock(mu_);
    auto asInt = [](const json &j, int dflt) -> int {
        return j.is_number() ? static_cast<int>(j.get<double>()) : dflt;
    };
    auto asDbl = [](const json &j, double dflt) -> double {
        return j.is_number() ? j.get<double>() : dflt;
    };
    agiEnabled_ = payload.value("enabled", agiEnabled_);
    const int dim = clampInt(asInt(payload.value("dim", json(128)), 128), 8, 4096);
    const int horizon = clampInt(asInt(payload.value("horizon", json(3)), 3), 1, 16);
    agiPragW_ = clampDouble(asDbl(payload.value("pragmaticWeight", json(1.0)), 1.0), 0.0, 10.0);
    agiIntrinW_ = clampDouble(asDbl(payload.value("intrinsicWeight", json(1.0)), 1.0), 0.0, 10.0);
    agiEpistW_ = clampDouble(asDbl(payload.value("epistemicWeight", json(0.25)), 0.25), 0.0, 10.0);
    agiAlpha_ = clampDouble(asDbl(payload.value("learningRate", json(0.05)), 0.05), 0.0, 1.0);
    agiGamma_ = clampDouble(asDbl(payload.value("discount", json(0.9)), 0.9), 0.0, 0.999);
    agiConsolidateEvery_ = static_cast<size_t>(clampInt(asInt(payload.value("consolidateEvery", json(16)), 16), 0, 4096));
    agiAdaptiveExploration_ = payload.value("adaptiveExploration", agiAdaptiveExploration_);

    // Seed the action space from the instinct action biases.
    std::vector<phoenix::agi::Action> actions;
    for (const auto &i : instinctEngine_.instincts()) {
        if (i.actionBias.empty()) continue;
        phoenix::agi::Action a;
        a.name = i.actionBias;
        a.embedding = {i.benefitWeight - i.harmWeight};  // scalar control direction
        actions.push_back(std::move(a));
    }
    /* Append registered real capabilities (tools / goals) so the MPC loop can
       choose among actual executable effects, not only instinct verbs. */
    for (auto &a : agiActionRegistry_.toPlannerActions()) {
        actions.push_back(std::move(a));
    }

    // Normalise all action embeddings to the same dimension so the forward
    // model has a fixed actionDim.  This is what lets the planner distinguish
    // tools with distinct one-hot embeddings.
    size_t actionDim = 1;
    for (const auto &a : actions) {
        actionDim = std::max(actionDim, a.embedding.size());
    }
    for (auto &a : actions) {
        padActionEmbedding(a.embedding, actionDim);
    }

    // Rebuild the controller: latent dim + actionDim + horizon.
    agiController_.configure(static_cast<size_t>(dim), actionDim, static_cast<size_t>(horizon));
    agiController_.setActions(std::move(actions));

    // Preferences track the current benefit-harm drive direction.
    // update() before evaluate(): currentActivations_ is a recomputed scratch,
    // never read what an earlier unrelated context left behind.
    instinctEngine_.update(sensationEngine_.active(), 1.0f);
    auto bh = instinctEngine_.evaluate(sensationEngine_.active());
    agiController_.bootstrapPreferences(
        phoenix::multimodal::projectToDimension(bh.driveVector, static_cast<size_t>(dim), 0x41474955U));

    // Optional: caller-supplied preference vector (useful for tests / manual steering).
    if (payload.contains("preferences") && payload["preferences"].is_array()) {
        std::vector<float> w;
        for (const auto &e : payload["preferences"]) {
            if (e.is_number()) w.push_back(e.get<float>());
        }
        if (!w.empty()) agiController_.setPreferences(w);
    }

    return json{{"ok", true}, {"result", agiController_.status()}};
}

json CognitionAutonomyManager::agiPlan(const json &payload) {
    std::lock_guard<std::mutex> lock(mu_);
    if (!agiEnabled_) return json{{"ok", false}, {"error", "agi disabled"}};
    auto scope = resolveAgiWriteScope(payload);
    /* Match iterate()'s binding rule: a bare agiPlan (no payload scope, no
       thread-scope guard) must bind the current running mission instead of
       falling through to the anonymous chat bucket — otherwise the plan reads
       a different model than the one the mission has been training. */
    if (scope.id == "anonymous" && missionEnabled_) {
        for (const auto &kv : missions_) {
            if (!kv.second.active())
                continue;
            scope = phoenix::memory::makeMissionScope(kv.first);
            break;
        }
    }
    auto &scopeAgi = phoenix::memory::ScopedTrainableMemory::instance().agiFor(
        scope, agiController_);
    auto &hot = phoenix::memory::ScopedTrainableMemory::instance().hot(scope);
    /* Context isolation: plan from THIS scope's sensations only, and never
       read instinct scratch activations left by another context's update. */
    const std::string ctxTag =
        payload.value("contextTag", std::string()).empty() ? scope.key()
                           : payload.value("contextTag", std::string());
    const auto planSens = sensationEngine_.activeFor(ctxTag);
    instinctEngine_.update(planSens, 1.0f);
    auto bh = instinctEngine_.evaluate(planSens);
    const size_t dim = scopeAgi.model().dim();
    std::vector<float> z = hot.agiLatent;
    if (z.empty()) {
        z = phoenix::multimodal::projectToDimension(bh.driveVector, dim, 0x41474955U);
        hot.agiLatent = z;
    }
    scopeAgi.bootstrapPreferences(
        phoenix::multimodal::projectToDimension(bh.driveVector, dim, 0x41474955U));
    const double driveCost = static_cast<double>(sensationEngine_.netArousalFor(ctxTag));
    const auto plan = scopeAgi.plan(z, driveCost, agiPragW_, agiIntrinW_, agiEpistW_);
    json out;
    out["ok"] = true;
    out["result"]["bestActionIndex"] = plan.bestAction;
    out["result"]["bestAction"] =
        (plan.bestAction >= 0 && plan.bestAction < static_cast<int>(scopeAgi.actions().size()))
            ? scopeAgi.actions()[static_cast<size_t>(plan.bestAction)].name
            : std::string();
    out["result"]["efe"] = plan.efe.toJson();
    out["result"]["driveCost"] = driveCost;
    out["result"]["model"] = scopeAgi.model().status();
    out["result"]["memoryScope"] = scope.key();
    return out;
}

json CognitionAutonomyManager::ingestAgiTransition(const json &payload) {
    std::lock_guard<std::mutex> lock(mu_);
    if (!agiEnabled_) return json{{"ok", false}, {"error", "agi disabled"}};
    auto toVec = [](const json &j) {
        std::vector<float> v;
        if (j.is_array()) for (const auto &e : j) if (e.is_number()) v.push_back(e.get<float>());
        return v;
    };
    std::vector<float> z = toVec(payload.value("z", json::array()));
    std::vector<float> a = toVec(payload.value("a", json::array()));
    std::vector<float> zNext = toVec(payload.value("zNext", json::array()));
    if (z.empty() || zNext.empty()) return json{{"ok", false}, {"error", "z and zNext required"}};
    const auto scope = resolveAgiWriteScope(payload);
    auto &scopeAgi = phoenix::memory::ScopedTrainableMemory::instance().agiFor(
        scope, agiController_);
    auto &hot = phoenix::memory::ScopedTrainableMemory::instance().hot(scope);
    const double surprise = scopeAgi.observe(z, a, zNext);
#ifdef PHOENIX_RACE_SENTINEL
    race_sentinel::fieldTouch(&hot, "agiLatent", true,
                              "ScopedTrainableMemory::bucket");
#endif
    hot.agiLatent = zNext;
    return json{{"ok", true},
                {"result", json{{"surprise", surprise},
                                {"episodes", scopeAgi.episodeCount()},
                                {"memoryScope", scope.key()}}}};
}

json CognitionAutonomyManager::registerAgiAction(const json &payload) {
    std::lock_guard<std::mutex> lock(mu_);
    phoenix::agi::AgiActionSpec spec = phoenix::agi::AgiActionSpec::fromJson(payload);
    if (spec.name.empty()) {
        return json{{"ok", false}, {"error", "action name required"}};
    }
    agiActionRegistry_.registerAction(std::move(spec));
    /* Rebuild the planner action space: instinct verbs + registered capabilities. */
    if (agiEnabled_) {
        std::vector<phoenix::agi::Action> actions;
        for (const auto &i : instinctEngine_.instincts()) {
            if (i.actionBias.empty()) continue;
            phoenix::agi::Action a;
            a.name = i.actionBias;
            a.embedding = {i.benefitWeight - i.harmWeight};
            actions.push_back(std::move(a));
        }
        for (auto &a : agiActionRegistry_.toPlannerActions()) actions.push_back(std::move(a));

        // Keep a fixed actionDim; pad shorter embeddings, reconfigure only if a
        // new action truly needs a larger embedding space.
        size_t actionDim = agiController_.model().actionDim();
        for (auto &a : actions) {
            padActionEmbedding(a.embedding, actionDim);
        }
        size_t neededDim = actionDim;
        for (const auto &a : actions) {
            neededDim = std::max(neededDim, a.embedding.size());
        }
        if (neededDim > actionDim) {
            agiController_.configure(
                agiController_.model().dim(), neededDim, agiController_.horizon());
            for (auto &a : actions) {
                padActionEmbedding(a.embedding, neededDim);
            }
        }
        agiController_.setActions(std::move(actions));
    }
    return json{{"ok", true}, {"result", agiActionRegistry_.toJson()}};
}

json CognitionAutonomyManager::listAgiActions() const {
    std::lock_guard<std::mutex> lock(mu_);
    return json{{"ok", true}, {"result", agiActionRegistry_.toJson()}};
}

void CognitionAutonomyManager::setAgiActionExecutor(AgiActionExecutor executor) {
    std::lock_guard<std::mutex> lock(mu_);
    agiActionExecutor_ = std::move(executor);
}

json CognitionAutonomyManager::executeAgiActionByName(const std::string &name,
                                                      const json &context) {
    /* v10.2: do NOT hold mu_ across the tool run.  A web search / shell /
       script call inside executeAgiAction can take seconds to minutes; holding
       the manager lock that whole time blocked status() and every other
       mission's instinct evaluation (observed: /api/cognition/autonomy/status
       timing out at 60 s).  It was also a latent self-deadlock: the
       replicate/summon branch reaches spawnMissionChild, which locks mu_. */
    phoenix::agi::AgiActionSpec specCopy;
    {
        std::lock_guard<std::mutex> lock(mu_);
        const auto *spec = agiActionRegistry_.find(name);
        if (!spec) return json{{"ok", false}, {"error", "action not found: " + name}};
        specCopy = *spec;
    }
    return executeAgiAction(specCopy, context);
}

json CognitionAutonomyManager::configureSubconscious(const json &payload) {
    std::lock_guard<std::mutex> lock(mu_);
    subconsciousEnabled_ = payload.value("enabled", subconsciousEnabled_);
    subProfile_ = phoenix::subconscious::SubconsciousProfile::fromJson(payload);
    /* Install the innate parameters into the three subconscious layers. */
    subProfile_.applyTo(sensationEngine_);
    subProfile_.applyTo(instinctEngine_);
    subProfile_.applyTo(agiController_);
    return json{{"ok", true}, {"result", subProfile_.toJson()}};
}

json CognitionAutonomyManager::configureSelfMind(const json &payload) {
    std::lock_guard<std::mutex> lock(mu_);
    return selfMind_.configure(payload);
}

json CognitionAutonomyManager::ingestSelfCorpus(const json &payload) {
    std::lock_guard<std::mutex> lock(mu_);
    return selfMind_.ingest(payload);
}

json CognitionAutonomyManager::selfMindStatus() const {
    std::lock_guard<std::mutex> lock(mu_);
    return json{{"ok", true}, {"result", selfMind_.status()}};
}

json CognitionAutonomyManager::selfProbe() {
    std::lock_guard<std::mutex> lock(mu_);
    return selfMind_.probe();
}

json CognitionAutonomyManager::tickSelfThought() {
    std::lock_guard<std::mutex> lock(mu_);
    return selfMind_.tickThought(json::object());
}

json CognitionAutonomyManager::configureStudy(const json &payload) {
    std::lock_guard<std::mutex> lock(mu_);
    json out = json::object();
    /* Remember the effective payload: importState() replays it so a state
       file cannot resurrect an older enable switch.  Plain per-key
       assignment (no nested merge): simpler and it keeps the cached object
       shaped exactly like the payload the gateway sent. */
    if (payload.is_object()) {
        for (auto it = payload.begin(); it != payload.end(); ++it)
            studyCfgCache_[it.key()] = it.value();
    }
    if (payload.contains("unitLearn")) out["unitLearn"] = unitLearner_.configure(payload["unitLearn"]);
    if (payload.contains("population")) out["population"] = population_.configure(payload["population"]);
    if (payload.contains("expert")) out["expert"] = tinyExpert_.configure(payload["expert"]);
    return json{{"ok", true}, {"result", out}};
}

json CognitionAutonomyManager::learnUnits(const json &payload) {
    std::lock_guard<std::mutex> lock(mu_);
    if (payload.contains("units") || payload.contains("memes")) {
        return unitLearner_.importUnits(payload);
    }
    const std::string text = payload.value("text", std::string());
    const auto learned = unitLearner_.learnEpisode(text);
    return json{{"ok", learned.value("ok", false)}, {"result", unitLearner_.sideChannel(learned)}};
}

json CognitionAutonomyManager::runPopulationGoal(const json &payload) {
    std::lock_guard<std::mutex> lock(mu_);
    return population_.runGoal(payload);
}

json CognitionAutonomyManager::summonTinyExpert(const json &payload) {
    std::lock_guard<std::mutex> lock(mu_);
    if (!tinyExpert_.enabled()) {
        return json{{"ok", false}, {"ran", false}, {"reason", "disabled"}};
    }
    auto trained = tinyExpert_.trainForGoal(payload);
    bool registered = false;
    if (trained.value("ok", false) && phoenix::summon::SummonRegistry::instance().enabled()) {
        const std::string name = payload.value("name", std::string("tiny-expert"));
        registered = tinyExpert_.registerSummon(name);
    }
    trained["registered"] = registered;
    return trained;
}

json CognitionAutonomyManager::noteFieldOpportunity(const std::string &text) {
    json out = json{{"ok", true},
                    {"unitLearn", false},
                    {"liveTurns", false},
                    {"expert", "skipped"}};
    if (text.empty()) return out;
    const std::string slice =
        text.size() > 512 ? text.substr(text.size() - 512) : text;
    bool runExpert = false;
    {
        std::lock_guard<std::mutex> lock(mu_);
        if (unitLearner_.enabled()) {
            const auto learned = unitLearner_.learnEpisode(slice);
            out["unitLearn"] = learned.value("ok", false);
        }
        if (selfMind_.enabled() && selfMind_.learnFromLiveTurns()) {
            const auto seen = selfMind_.observeUtterance("self", slice);
            out["liveTurns"] = seen.value("ok", false);
        }
        /* v10.2 population domain coupling: feed the layer the 8-feature field
           state so its individuals compete on real mission data.  Before this,
           runGoal() was never called and goalsRun stayed 0 forever. */
        if (population_.enabled()) {
            json now = json::object();
            now["deliverable"] = text;
            now["tick"] = static_cast<double>(loopTickCount_.load());
            if (lastFieldState_.is_object() && !lastFieldState_.empty()) {
                const json goal =
                    phoenix::study::populationGoal(lastFieldState_, now);
                const auto ran = population_.runGoal(goal);
                out["population"] = ran.value("ok", false);
            }
            lastFieldState_ = now;
        }
        if (tinyExpert_.enabled()) {
            /* v10.1: the expert accumulates on a pure 5-minute cadence.  The
               previous gate also required the field text to CHANGE, but the
               mission field text repeats (the same goal/deliverable tail), so
               in practice it never fired and the weights froze for days.
               Accumulation is the goal here; the changed-text condition is
               removed, the throttle stays. */
            const auto nowMs =
                std::chrono::duration_cast<std::chrono::milliseconds>(
                    std::chrono::steady_clock::now().time_since_epoch())
                    .count();
            if (lastFieldTrainMs_ == 0 || nowMs - lastFieldTrainMs_ > 300000) {
                lastFieldGoal_ = slice;
                lastFieldTrainMs_ = nowMs;
                runExpert = true;
            }
        }
    }
    if (runExpert) {
        /* v10.2: hand the pass to the training worker instead of running it
           inline.  The caller (a mission tick) returns immediately, so the
           CPU-bound corpus scan + SGD epochs overlap with the next GPU
           decode instead of stalling the mission loop. */
        enqueueExpertTraining(slice);
        out["expert"] = "queued";
    }
    return out;
}

void CognitionAutonomyManager::ensureTrainingWorker() {
    std::lock_guard<std::mutex> lk(trainMu_);
    if (trainThread_.joinable()) return;
    trainStop_ = false;
    trainThread_ = std::thread([this] { trainingWorkerLoop(); });
}

void CognitionAutonomyManager::stopTrainingWorker() {
    {
        std::lock_guard<std::mutex> lk(trainMu_);
        trainStop_ = true;
        trainQueue_.clear();
    }
    trainCv_.notify_all();
    if (trainThread_.joinable()) trainThread_.join();
}

void CognitionAutonomyManager::enqueueExpertTraining(const std::string &slice) {
    ensureTrainingWorker();
    {
        std::lock_guard<std::mutex> lk(trainMu_);
        /* One pending pass is enough: every pass walks the same project tree,
           so a backlog would just repeat itself (and would delay shutdown). */
        if (!trainQueue_.empty()) return;
        trainQueue_.push_back(slice);
    }
    trainCv_.notify_one();
}

void CognitionAutonomyManager::trainingWorkerLoop() {
    for (;;) {
        std::string slice;
        {
            std::unique_lock<std::mutex> lk(trainMu_);
            trainCv_.wait(lk,
                          [this] { return trainStop_ || !trainQueue_.empty(); });
            if (trainStop_ && trainQueue_.empty()) return;
            slice = trainQueue_.front();
            trainQueue_.pop_front();
        }
        trainBusy_.store(true, std::memory_order_relaxed);
        json trained = json::object();
        try {
            trained = tinyExpert_.trainProjectTree(
                phoenix::runtime_paths::projectRoot().string());
            if (!trained.value("ok", false)) {
                trained = summonTinyExpert(
                    json{{"goal", slice}, {"name", std::string("tiny-expert")}});
            }
        } catch (const std::exception &e) {
            trained = json{{"ok", false}, {"reason", e.what()}};
        } catch (...) {
            trained = json{{"ok", false}, {"reason", "exception"}};
        }
        {
            std::lock_guard<std::mutex> lk(mu_);
            lastExpertTrain_ = trained;
        }
        trainJobsDone_.fetch_add(1, std::memory_order_relaxed);
        trainBusy_.store(false, std::memory_order_relaxed);
    }
}

json CognitionAutonomyManager::projectPathScore(const std::string &text) const {
    return tinyExpert_.scoreProjectText(text);
}

json CognitionAutonomyManager::assignMission(const json &payload) {
    std::lock_guard<std::mutex> lock(mu_);
    const json &p = payload.is_null() ? json::object() : payload;
    missionEnabled_ = p.value("enabled", missionEnabled_);
    missionMutationRate_ = static_cast<float>(clampDouble(p.value("mutationRate", missionMutationRate_), 0.0, 10.0));
    missionMaxReplicas_ = static_cast<size_t>(
        clampInt(p.value("maxReplicas", static_cast<int>(missionMaxReplicas_)), 0, 64));
    missionMaxReplicaDepth_ = static_cast<size_t>(
        clampInt(p.value("maxReplicaDepth", static_cast<int>(missionMaxReplicaDepth_)), 0, 16));
    /* v8.x C3: evolution gate (default OFF).  The lineage is recorded either
       way (audit); the softmax step factor only applies when enabled. */
    if (p.contains("evolutionEnabled")) {
        missionEvolutionEnabled_ = p.value("evolutionEnabled", false);
    }
    /* v10.1 evolution-efficiency knobs (default off = pre-v10.1 behaviour). */
    if (p.contains("annealPerGen") && p["annealPerGen"].is_number()) {
        missionAnnealPerGen_ = static_cast<double>(p["annealPerGen"].get<double>());
    }
    if (p.contains("earlyStop") && p["earlyStop"].is_boolean()) {
        missionEarlyStop_ = p["earlyStop"].get<bool>();
    }
    /* Context packing: user chooses summary vs full+summary, optional GNN,
       and ctx size (4096 / 16384). */
    if (p.contains("contextPack") && p["contextPack"].is_string()) {
        const std::string m = p["contextPack"].get<std::string>();
        if (m == "summary" || m == "full_and_summary") missionContextPack_ = m;
    }
    if (p.contains("includeGnnSummary") && p["includeGnnSummary"].is_boolean())
        missionIncludeGnnSummary_ = p["includeGnnSummary"].get<bool>();
    {
        int ctx = p.value("ctxSize", p.value("ctxTokens", missionCtxTokens_));
        if (ctx < 2048) ctx = 2048;
        if (ctx > 32768) ctx = 32768;
        missionCtxTokens_ = ctx;
    }
    if (p.contains("gnnSummary") && p["gnnSummary"].is_string())
        missionGnnSummary_ = p["gnnSummary"].get<std::string>();
    if (p.value("enabled", false)) {
        registerWithSafetyRegistry(); /* mission lifecycle begins: register */
    }
    phoenix::mission::Mission m;
    m.id = p.value("id", std::string());
    m.goal = p.value("goal", std::string());
    m.deadlineSec = clampDouble(p.value("deadlineSec", 300.0), 1.0, 3.2e7);
    m.painGainPerSec = static_cast<float>(clampDouble(p.value("painGainPerSec", 0.01), 0.0, 100.0));
    m.maxPain = static_cast<float>(clampDouble(p.value("maxPain", 1.0), 0.0, 1.0));
    m.pressureMode = p.value("pressureMode", std::string("asymptotic"));
    if (m.pressureMode != "linear" && m.pressureMode != "logarithmic" &&
        m.pressureMode != "expression" && m.pressureMode != "asymptotic") {
      m.pressureMode = "asymptotic";
    }
    m.pressureHorizonSec = clampDouble(p.value("pressureHorizonSec", 3600.0), 60.0, 3.2e7);
    m.pressureTauSec = clampDouble(p.value("pressureTauSec", 86400.0), 1.0, 3.2e7);
    if (!p.contains("pressureTauSec"))
      m.pressureTauSec =
          phoenix::mission::inferPressureTauSec(m.goal, m.pressureTauSec);
    /* Starvation floor (default 0.05): an unfinished mission keeps at least
       this much pressure so the loop never starves on a near-zero
       asymptotic tau. */
    m.pressureFloor = static_cast<float>(
        clampDouble(p.value("pressureFloor", 0.05), 0.0, 1.0));
    m.pressureExpr = p.value("pressureExpr", std::string("Pmax*tanh(t/tau)"));
    if (m.pressureExpr.empty()) m.pressureExpr = "Pmax*tanh(t/tau)";
    /* A mission without a goal is a no-op (config-only enable). */
    if (m.goal.empty()) {
        return json{{"ok", true}, {"result", missionsStatusLocked()}};
    }
    /* Fresh lifecycle counters BEFORE id allocation so a new goal never
       inherits a stale iteration (~1007) from autonomy_state.json.
       Do not reset while another mission is still Running — that is how
       dual-mission Helios+ops ticks stole each other's iteration. */
    if (m.id.empty()) {
        m.id = "mission-" +
               std::to_string(static_cast<unsigned long long>(nowMs() % 10000000ULL));
    }
    bool othersRunning = false;
    for (const auto &kv : missions_) {
        if (kv.first != m.id && kv.second.active()) {
            othersRunning = true;
            break;
        }
    }
    if (!othersRunning) {
        iteration_ = 0;
        loopTickCount_.store(0, std::memory_order_relaxed);
        loopLastTickAtMs_.store(0, std::memory_order_relaxed);
    }
    try {
        phoenix::memory::ScopedTrainableMemory::instance().releaseMission(m.id);
    } catch (...) {
    }
    missionGnnSummaries_.erase(m.id);
    if (defaultMissionId_ == m.id)
        missionGnnSummary_.clear();
    if (p.contains("genome") && p["genome"].is_object()) {
        missionGenome_ = phoenix::mission::MissionGenome::fromJson(p["genome"]);
    }
    /* v8.x concurrent missions: id = key.  Re-assigning an existing id
       restarts THAT task (its deliverable/children reset); a new id runs
       alongside the others without touching them. */
    defaultMissionId_ = m.id;
    try {
        const std::string wsRoot = phoenix::resolveConfig<std::string>(
            "mission.workspaceDir",
            std::string("./runtime_store/mission_workspace"),
            "AI_MISSION_WORKSPACE");
        phoenix::mission::workspaceResetScope(wsRoot, m.id);
        phoenix::mission::workspaceCacheClearScope(m.id);
    } catch (...) {
        /* workspace reset is best-effort; deliberator still starts from empty */
    }
    auto it = missions_.find(m.id);
    if (it == missions_.end()) it = missions_.try_emplace(m.id).first;
    it->second.setMaxReplicas(missionMaxReplicas_);
    it->second.setMaxReplicaDepth(missionMaxReplicaDepth_);
    it->second.setEvolutionEnabled(missionEvolutionEnabled_);
    it->second.setEvolutionAnnealPerGen(missionAnnealPerGen_);
    it->second.setEvolutionEarlyStop(missionEarlyStop_);
    it->second.assign(m, missionGenome_);
    /* Optional parent-scope model route (same registry the helper boxes
       use).  A mission assigned with model=granite_moe_e0 runs its own
       ticks on that endpoint, so a budget A/B can be measured on the same
       model that the (1+lambda) selection runs on. */
    {
        const std::string parentModel = p.value("model", std::string());
        if (!parentModel.empty())
            phoenix::summon::SummonRegistry::instance().setScopeModel(
                m.id, parentModel);
        else
            /* An assign without a model must NOT inherit the model of the
               previous generation of this scope: a carrier that was a Granite
               reviewer in gen0 kept the Granite override in gen1, so its edit
               tick went to the reviewer model (prose / timeout) instead of the
               source-edit tool. */
            phoenix::summon::SummonRegistry::instance().clearScopeModel(m.id);
    }
    phoenix::inference::blockLowPriorityGenerates().store(
        false, std::memory_order_release);
    return json{{"ok", true}, {"result", it->second.stats()}};
}

json CognitionAutonomyManager::missionStatus() const {
    /* v10.2 latency: take cheap value snapshots under mu_, then build the
       (multi-MB) JSON AFTER unlocking.  The old path serialised every
       mission's stats (deliverables included, 3.3 MB observed) while holding
       mu_, convoying the drogon HTTP threads and delaying /api/health. */
    using phoenix::mission::MissionStatsSnapshot;
    std::vector<std::pair<std::string, MissionStatsSnapshot>> snaps;
    bool haveDefault = false;
    MissionStatsSnapshot defaultSnap;
    bool enabled = false;
    std::string defaultId;
    nlohmann::json genomeJson;
    std::string contextPack;
    bool includeGnnSummary = false;
    int ctxTokens = 0;
    {
        std::lock_guard<std::mutex> lock(mu_);
        snaps.reserve(missions_.size());
        for (const auto &kv : missions_) {
            snaps.emplace_back(kv.first, kv.second.statsSnapshot());
        }
        enabled = missionEnabled_;
        defaultId = defaultMissionId_;
        if (!defaultMissionId_.empty()) {
            auto dit = missions_.find(defaultMissionId_);
            if (dit != missions_.end()) {
                defaultSnap = dit->second.statsSnapshot();
                haveDefault = true;
            }
        }
        genomeJson = missionGenome_.toJson();
        contextPack = missionContextPack_;
        includeGnnSummary = missionIncludeGnnSummary_;
        ctxTokens = missionCtxTokens_;
    }
    nlohmann::json arr = nlohmann::json::array();
    for (const auto &entry : snaps) {
        arr.push_back(nlohmann::json{{"id", entry.first},
                                     {"stats", phoenix::mission::MissionLifecycle::statsSnapshotToJson(entry.second)}});
    }
    nlohmann::json legacyStats =
        nlohmann::json{{"mission", nlohmann::json{{"state", 0}}},
                       {"pressure", 0.0},
                       {"completions", 0},
                       {"children", nlohmann::json::array()}};
    if (haveDefault)
        legacyStats = phoenix::mission::MissionLifecycle::statsSnapshotToJson(defaultSnap);
    return json{{"ok", true},
                {"result", json{{"enabled", enabled},
                                {"missions", arr},
                                {"defaultMissionId", defaultId},
                                /* legacy single-mission view */
                                {"stats", legacyStats},
                                {"genome", genomeJson},
                                {"contextPack", contextPack},
                                {"includeGnnSummary", includeGnnSummary},
                                {"ctxSize", ctxTokens}}}};
}

/* v10.2 UI: compact mission status.  Same cheap snapshot copy under mu_ as
   missionStatus(), but only the fields a polling panel renders.  No
   deliverable, no genome, no child array: on the observed production state
   that is ~1.5 KB instead of ~3.3 MB per poll. */
json CognitionAutonomyManager::missionStatusCompact() const {
    using phoenix::mission::MissionStatsSnapshot;
    std::vector<std::pair<std::string, MissionStatsSnapshot>> snaps;
    bool enabled = false;
    std::string defaultId;
    {
        std::lock_guard<std::mutex> lock(mu_);
        snaps.reserve(missions_.size());
        for (const auto &kv : missions_) {
            snaps.emplace_back(kv.first, kv.second.statsSnapshot());
        }
        enabled = missionEnabled_;
        defaultId = defaultMissionId_;
    }
    const auto nowMs = std::chrono::duration_cast<std::chrono::milliseconds>(
                           std::chrono::system_clock::now().time_since_epoch())
                           .count();
    auto stateName = [](phoenix::mission::MissionState s) -> const char * {
        switch (s) {
        case phoenix::mission::MissionState::Idle: return "idle";
        case phoenix::mission::MissionState::Running: return "running";
        case phoenix::mission::MissionState::Completed: return "completed";
        case phoenix::mission::MissionState::Failed: return "failed";
        }
        return "unknown";
    };
    nlohmann::json arr = nlohmann::json::array();
    for (const auto &entry : snaps) {
        const auto &s = entry.second;
        const auto &m = s.mission;
        arr.push_back(nlohmann::json{
            {"id", entry.first},
            {"state", static_cast<int>(m.state)},
            {"stateName", stateName(m.state)},
            {"pressure", s.pressure},
            {"completionTimeMs", s.completionTimeMs},
            {"children", s.children.size()},
            {"deliverableChars", m.deliverable.size()},
            {"goalChars", m.goal.size()},
            {"elapsedSec", m.elapsedSec(static_cast<std::uint64_t>(nowMs))}});
    }
    return json{{"ok", true},
                {"compact", true},
                {"result", json{{"enabled", enabled},
                                {"defaultMissionId", defaultId},
                                {"missions", arr}}}};
}

json CognitionAutonomyManager::missionContextOptions() const {
    std::lock_guard<std::mutex> lock(mu_);
    return json{{"ok", true},
                {"result", json{{"contextPack", missionContextPack_},
                                {"includeGnnSummary", missionIncludeGnnSummary_},
                                {"ctxSize", missionCtxTokens_},
                                {"gnnSummary", missionGnnSummary_}}}};
}

void CognitionAutonomyManager::setMissionGnnSummary(const std::string &summary) {
    std::string id;
    {
        std::lock_guard<std::mutex> lock(mu_);
        id = defaultMissionId_;
    }
    if (!id.empty())
        setMissionGnnSummaryFor(id, summary);
    else {
        std::lock_guard<std::mutex> lock(mu_);
        missionGnnSummary_ = summary;
        if (missionGnnSummary_.size() > 4096)
            missionGnnSummary_.resize(4096);
    }
}

void CognitionAutonomyManager::setMissionGnnSummaryFor(
    const std::string &missionId, const std::string &summary) {
    std::string id = phoenix::memory::sanitizeScopeId(missionId);
    if (id.rfind("mission:", 0) == 0)
        id = id.substr(8);
    if (id.empty())
        return;
    std::string s = summary;
    if (s.size() > 4096)
        s.resize(4096);
    {
        std::lock_guard<std::mutex> lock(mu_);
        missionGnnSummaries_[id] = s;
        if (id == defaultMissionId_)
            missionGnnSummary_ = s;
    }
    /* Thread-safe write (see ScopedTrainableMemory::setGnnSummary): the
       gateway may write the same scope's summary concurrently. */
    phoenix::memory::ScopedTrainableMemory::instance().setGnnSummary(
        phoenix::memory::makeMissionScope(id), s);
}

std::string CognitionAutonomyManager::missionGnnSummaryFor(
    const std::string &missionId) const {
    std::string id = phoenix::memory::sanitizeScopeId(missionId);
    if (id.rfind("mission:", 0) == 0)
        id = id.substr(8);
    std::lock_guard<std::mutex> lock(mu_);
    auto it = missionGnnSummaries_.find(id);
    if (it != missionGnnSummaries_.end())
        return it->second;
    return std::string();
}

json CognitionAutonomyManager::reportMissionOutcome(const json &payload) {
    json stats;
    std::string persistPath;
    bool stopLoop = false;
    {
        std::lock_guard<std::mutex> lock(mu_);
        const json &p = payload.is_null() ? json::object() : payload;
        const bool achieved = p.value("goalAchieved", false);
        /* v8.x concurrent missions: outcome applies to the payload missionId
           (default = last assigned).  Other running tasks are untouched. */
        phoenix::mission::MissionLifecycle *msn =
            missionByIdLocked(p.value("missionId", std::string()));
        if (!msn)
            return json{{"ok", false}, {"error", "no such mission"}};
        const std::string doneId = msn->mission().id;
        /* No hand-off: before the goal completes, pressure only grows and this
           instance keeps going.  Successors replicated by this instance stay in
           the children list (observability); judgement stays with the caller. */
        if (achieved) {
            msn->markComplete();
            if (msn->evolutionEnabled()) {
                missionGenome_ = msn->genome();
                agiAlpha_ = std::clamp(
                    static_cast<double>(missionGenome_.learningRate), 0.001, 0.5);
            }
        } else {
            msn->markFailed();
        }
        stats = msn->stats();
        missionGnnSummaries_.erase(doneId);
        missionPauseTicks_.erase(doneId);
        if (defaultMissionId_ == doneId)
            missionGnnSummary_.clear();
        try {
            phoenix::memory::ScopedTrainableMemory::instance().releaseMission(
                doneId);
        } catch (...) {
        }
        persistPath = loopPersistPath_;
        bool anyActive = false;
        for (const auto &kv : missions_) {
            if (kv.second.active()) {
                anyActive = true;
                break;
            }
        }
        retargetDefaultMissionLocked();
        if (!anyActive) {
            loopStop_.store(true, std::memory_order_release);
            stopLoop = true;
            /* Close the report→next-tick race: file-edit already set
               inFlight=0, wait returned in ~150ms (retest8 reportMs=182),
               then the already-snapshotted next 256-token tick leased
               --parallel 1 and complete-ask hit llama-slot-busy. */
            phoenix::inference::blockLowPriorityGenerates().store(
                true, std::memory_order_release);
        }
    }
    /* Wait last-tick out. If the n_predict budget expires and the slot
       is still held, cancel via drain+FIN /phx/cancel (no RST), then
       wait until inFlight=0 AND slotsHeld=0 before returning so the
       following ask cannot inherit llama-slot-busy or this abort epoch. */
    const int nPredict = std::max(
        256, phoenix::cfgOr<int>("mission.deliberateMaxTokens", 256));
    const int waitBudget =
        phoenix::inference::effectiveLastTickIdleWaitMs(nPredict);
    const int drainBudget =
        phoenix::inference::effectiveLastTickCancelDrainWaitMs();
    const int settleBudget =
        phoenix::inference::effectiveLastTickCancelSettleMs();
    /* v10.1: this runs on a drogon HTTP worker.  Waiting the full last-tick
       budget (692 s) here pinned one of the (default) four workers; four
       concurrent reports starved /api/health and /api/system/status (the
       2026-11-24 incident saw 4.9-16.8 s holds).  Wait ~1 s synchronously,
       then let ONE detached worker finish the same drain/cancel with the
       original absolute deadline.  See doc/v10.1/thread_and_wait_idle.md. */
    int syncBudgetCfg = 1000;
    try {
        syncBudgetCfg = phoenix::cfgOr<int>("mission.reportWaitIdleSyncMs", 1000);
    } catch (...) {
    }
    const int syncBudget = std::min(
        waitBudget, phoenix::inference::reportWaitIdleSyncBudgetMs(syncBudgetCfg));
    const auto rel = phoenix::inference::waitThenCancelLastTickBounded(
        syncBudget, waitBudget, drainBudget, settleBudget);
    {
        std::ostringstream line;
        line << "[mission-report] wait-idle sec="
             << (static_cast<double>(rel.waitMs) / 1000.0)
             << " budgetSec=" << (static_cast<double>(waitBudget) / 1000.0)
             << " idle=" << ((rel.idle && !rel.cancelled) ? 1 : 0)
             << " inFlight=" << rel.waitInFlight
             << " slots=" << rel.waitSlots
             << " syncBudgetMs=" << syncBudget
             << " mode=bounded";
        phoenix::inference::logMissionReportLine(line.str());
    }
    if (rel.budgetExceeded) {
        std::ostringstream line;
        line << "[mission-report] wait-idle budget exceeded"
             << " syncBudgetMs=" << syncBudget
             << " elapsedMs=" << rel.waitMs
             << " inFlight=" << rel.waitInFlight
             << " slots=" << rel.waitSlots
             << " remainingBudgetMs=" << std::max(0, waitBudget - rel.waitMs)
             << " action="
             << (rel.asyncStarted ? "async-drain-cancel"
                                  : "async-already-running");
        phoenix::inference::logMissionReportLine(line.str());
    }
    if (rel.cancelled) {
        phoenix::inference::logMissionReportLine(
            "[mission-report] last-tick still busy; cancel drain+FIN "
            "/phx/cancel");
        std::ostringstream line;
        line << "[mission-report] cancel-drain sec="
             << (static_cast<double>(rel.drainMs) / 1000.0)
             << " settleSec="
             << (static_cast<double>(settleBudget) / 1000.0)
             << " idle=" << (rel.idle ? 1 : 0)
             << " inFlight=" << rel.inFlight
             << " slots=" << rel.slots;
        phoenix::inference::logMissionReportLine(line.str());
    }
    if (stopLoop || !persistPath.empty()) {
        try {
            nlohmann::json state = exportState();
            if (!persistAutonomyStateFile(persistPath, state))
                std::cerr << "[autonomy-state] report persist failed; previous file kept"
                          << std::endl;
        } catch (const std::exception &e) {
            std::cerr << "[autonomy-state] report persist exception: " << e.what() << std::endl;
        } catch (...) {
            std::cerr << "[autonomy-state] report persist exception" << std::endl;
        }
    }
    return json{{"ok", true}, {"result", stats}};
}

void CognitionAutonomyManager::setMissionDeliberator(MissionDeliberator fn) {
    std::lock_guard<std::mutex> lock(mu_);
    missionDeliberator_ = std::move(fn);
}

json CognitionAutonomyManager::appendMissionDeliverable(const json &payload) {
    std::lock_guard<std::mutex> lock(mu_);
    const json &p = payload.is_null() ? json::object() : payload;
    const std::string text = trimLocal(p.value("text", std::string()));
    if (text.empty())
        return json{{"ok", false}, {"error", "deliverable text required"}};
    phoenix::mission::MissionLifecycle *msn =
        missionByIdLocked(p.value("missionId", std::string()));
    if (!msn)
        return json{{"ok", false}, {"error", "no such mission"}};
    msn->appendDeliverable(text);
    return json{{"ok", true}, {"result", msn->stats()}};
}

json CognitionAutonomyManager::setMissionDeliverable(const json &payload) {
    std::lock_guard<std::mutex> lock(mu_);
    const json &p = payload.is_null() ? json::object() : payload;
    const std::string text = p.value("text", std::string());
    phoenix::mission::MissionLifecycle *msn =
        missionByIdLocked(p.value("missionId", std::string()));
    if (!msn)
        return json{{"ok", false}, {"error", "no such mission"}};
    msn->setDeliverable(text);
    return json{{"ok", true}, {"result", msn->stats()}};
}

json CognitionAutonomyManager::spawnMissionChild(const json &payload) {
    std::lock_guard<std::mutex> lock(mu_);
    const json &p = payload.is_null() ? json::object() : payload;
    phoenix::mission::MissionLifecycle *msn =
        missionByIdLocked(p.value("missionId", std::string()));
    if (!msn) {
        const std::string id = defaultMissionId_.empty()
                                   ? std::string("mission-default")
                                   : defaultMissionId_;
        auto it = missions_.try_emplace(id).first;
        if (defaultMissionId_.empty()) defaultMissionId_ = id;
        msn = &it->second;
    }
    const float rate = static_cast<float>(clampDouble(p.value("mutationRate", missionMutationRate_), 0.0, 10.0));
    const auto parent = (p.contains("genome") && p["genome"].is_object())
                            ? phoenix::mission::MissionGenome::fromJson(p["genome"])
                            : missionGenome_;
    /* v8.2: subgoal = the bounded request this box must fulfil. */
    const std::string subgoal = p.value("subgoal", p.value("userPrompt", std::string()));
    const std::string parentId = p.value("parentId", std::string());
    /* v8.6 summon: optional model field - the box runs on a registered
       external endpoint instead of the base model.  Empty = base.  An
       unregistered name is rejected so a typo never silently falls back
       to the base model. */
    std::string model = p.value("model", std::string());
    /* Fair-selection default: a helper box runs on the same model as its
       parent mission unless the caller names one.  Otherwise the parent
       (8B) and the boxes (Granite) have incomparable work times. */
    if (model.empty()) {
        const std::string pm =
            phoenix::summon::SummonRegistry::instance().modelForScope(
                msn->mission().id);
        if (!pm.empty()) model = pm;
    }
    if (!model.empty() &&
        !phoenix::summon::SummonRegistry::instance().find(model)) {
        return json{{"ok", false},
                    {"error", "unknown summon model: " + model +
                                  " (register it under summon.models)"}};
    }
    const auto child = msn->recordChild(parent, rate, subgoal, parentId, model);
    if (!model.empty()) {
        phoenix::summon::SummonRegistry::instance().setScopeModel(
            msn->mission().id + "/children/" + child.id, model);
    }
    return json{{"ok", true}, {"result", child.toJson()}};
}

json CognitionAutonomyManager::markMissionChildDone(const json &payload) {
    std::lock_guard<std::mutex> lock(mu_);
    const json &p = payload.is_null() ? json::object() : payload;
    const std::string childId = p.value("childId", std::string());
    if (childId.empty())
        return json{{"ok", false}, {"error", "childId required"}};
    phoenix::mission::MissionLifecycle *msn =
        missionByIdLocked(p.value("missionId", std::string()));
    if (!msn)
        return json{{"ok", false}, {"error", "no such mission"}};
    if (!msn->markChildDone(childId))
        return json{{"ok", false}, {"error", "unknown child: " + childId}};
    if (msn->evolutionEnabled()) {
        missionGenome_ = msn->genome();
        agiAlpha_ = std::clamp(static_cast<double>(missionGenome_.learningRate),
                               0.001, 0.5);
    }
    return json{{"ok", true}, {"result", msn->stats()}};
}

/* ============== v8.x concurrent missions ============== */

phoenix::mission::MissionLifecycle *CognitionAutonomyManager::missionByIdLocked(
    const std::string &id) {
    const std::string key = id.empty() ? defaultMissionId_ : id;
    if (key.empty()) return nullptr;
    auto it = missions_.find(key);
    return it == missions_.end() ? nullptr : &it->second;
}

std::string CognitionAutonomyManager::defaultMissionId() const {
    std::lock_guard<std::mutex> lock(mu_);
    return defaultMissionId_;
}

nlohmann::json CognitionAutonomyManager::missionsStatusLocked() const {
    nlohmann::json arr = nlohmann::json::array();
    for (const auto &kv : missions_) {
        arr.push_back(kv.second.stats());
    }
    return nlohmann::json{{"ok", true},
                          {"result",
                           nlohmann::json{{"enabled", missionEnabled_},
                                          {"missions", arr},
                                          {"count", missions_.size()},
                                          {"defaultMissionId", defaultMissionId_},
                                          /* legacy single-mission view */
                                          {"stats",
                                           [&]() {
                                               nlohmann::json legacy =
                                                   nlohmann::json{
                                                       {"mission",
                                                        nlohmann::json{{"state", 0}}},
                                                       {"pressure", 0.0},
                                                       {"completions", 0},
                                                       {"children",
                                                        nlohmann::json::array()}};
                                               if (!defaultMissionId_.empty()) {
                                                   auto dit =
                                                       missions_.find(defaultMissionId_);
                                                   if (dit != missions_.end())
                                                       legacy = dit->second.stats();
                                               }
                                               return legacy;
                                           }()},
                                          {"genome", missionGenome_.toJson()},
                                          {"contextPack", missionContextPack_}}}};
}

json CognitionAutonomyManager::missionLineage() const {
    std::lock_guard<std::mutex> lock(mu_);
    nlohmann::json all = nlohmann::json::array();
    for (const auto &kv : missions_) {
        const auto one = kv.second.lineage();
        all.push_back(nlohmann::json{{"missionId", kv.first},
                                     {"lineage", one}});
    }
    return nlohmann::json{{"ok", true},
                          {"result", nlohmann::json{{"missions", all},
                                                    {"count", missions_.size()}}}};
}

json CognitionAutonomyManager::resetMissionLineage() {
    std::lock_guard<std::mutex> lock(mu_);
    for (auto &kv : missions_) kv.second.resetLineage();
    /* aggregate inline - missionLineage() re-locks mu_ and would deadlock */
    nlohmann::json all = nlohmann::json::array();
    for (const auto &kv : missions_) {
        all.push_back(nlohmann::json{{"missionId", kv.first},
                                     {"lineage", kv.second.lineage()}});
    }
    return nlohmann::json{{"ok", true},
                          {"result", nlohmann::json{{"missions", all},
                                                    {"count", missions_.size()}}}};
}

json CognitionAutonomyManager::configureMcp(const json &payload) {
    std::lock_guard<std::mutex> lock(mu_);
#ifdef PHOENIX_RACE_SENTINEL
    race_sentinel::ShadowZone rs_zone_mcp_write("CognitionAutonomyManager::mu_");
#endif
    const json &p = payload.is_null() ? json::object() : payload;
    std::string err;
    mcpManager_.configure(p, err);
    mcpEnabled_ = p.value("enabled", false);
    mcpActionMap_.clear();
    nlohmann::json report = mcpManager_.startAll();
    nlohmann::json toolSnapshot = nlohmann::json::array();
    if (mcpEnabled_) {
        /* expose every MCP tool as a planner action (category "mcp") */
        toolSnapshot = mcpManager_.listTools();
        for (const auto &entry : toolSnapshot) {
            const std::string server = entry.value("server", std::string());
            const nlohmann::json &tool = entry["tool"];
            const std::string toolName = tool.value("name", std::string());
            if (server.empty() || toolName.empty()) continue;
            const std::string actionName = "mcp." + server + "." + toolName;
            phoenix::agi::AgiActionSpec spec;
            spec.name = actionName;
            spec.category = "mcp";
            spec.addonType = "mcp";
            spec.description = tool.value("description", std::string("MCP tool " + toolName));
            agiActionRegistry_.registerAction(spec);
            mcpActionMap_[actionName] = {server, toolName};
        }
    }
    return json{{"ok", true},
                {"result", json{{"enabled", mcpEnabled_},
                                {"report", report},
                                {"tools", toolSnapshot}}}};
}

json CognitionAutonomyManager::listMcpTools() const {
    std::lock_guard<std::mutex> lock(mu_);
    return json{{"ok", true}, {"result", mcpManager_.listTools()}};
}

json CognitionAutonomyManager::callMcpTool(const json &payload) {
    std::lock_guard<std::mutex> lock(mu_);
    const json &p = payload.is_null() ? json::object() : payload;
    const std::string server = p.value("server", std::string());
    const std::string tool = p.value("tool", std::string());
    const nlohmann::json args = p.contains("arguments") ? p["arguments"]
                                                       : nlohmann::json::object();
    nlohmann::json out = mcpManager_.callTool(server, tool, args);
    return json{{"ok", out.value("ok", false)}, {"result", out}};
}


void CognitionAutonomyManager::registerWithSafetyRegistry() {
    if (safetyRegistered_) return;
    safetyRegistered_ = true;
    safetyRegId_ = phoenix::safety::InstanceRegistry::instance().registerInstance(
        "cognition-autonomy", "manager", [this] {
            /* E-stop stop handler: kill this instance's autonomous activity.
               Idempotent and safe to run on any thread except the loop thread
               itself (which is why we only flag, not join, there). */
            loopStop_.store(true, std::memory_order_release);
            phoenix::inference::requestShutdownAbort();
            mcpManager_.stopAll();
            /* Do not join here: E-stop can run on a Drogon worker. */
        });
}

void CognitionAutonomyManager::unregisterFromSafetyRegistry() {
    if (safetyRegistered_) {
        phoenix::safety::InstanceRegistry::instance().unregister(safetyRegId_);
        safetyRegistered_ = false;
        safetyRegId_ = 0;
    }
}

json CognitionAutonomyManager::interject(const json &payload) {
    std::lock_guard<std::mutex> lock(mu_);
    if (phoenix::safety::EmergencyStop::instance().latched()) {
        return json{{"ok", false}, {"error", "emergency stop engaged: interjection rejected"}};
    }
    const json &p = payload.is_null() ? json::object() : payload;
    const std::string text = trimLocal(p.value("text", std::string()));
    if (text.empty()) {
        return json{{"ok", false}, {"error", "interjection text required"}};
    }
    /* Scope-tag the interjection when the caller names a session/mission, so
       a note for mission A is never consumed by chat B's tick.  No id in the
       payload keeps the legacy global delivery. */
    std::string scopeKey;
    {
        const auto injScope = phoenix::memory::memoryScopeFromPayload(p);
        if (injScope.valid() && injScope.id != "anonymous")
            scopeKey = injScope.key();
    }
    interjections_.push_back(Interjection{nowMs(), scopeKey, text});
    if (interjections_.size() > 64) interjections_.erase(interjections_.begin());
    nlohmann::json out = json{{"ok", true}, {"queued", interjections_.size()}};
    if (!scopeKey.empty()) out["memoryScope"] = scopeKey;
    /* optional mid-flight goal amendment: the mission is REDIRECTED, not
       restarted (start time and pressure are preserved).  v8.x concurrent:
       targets payload.missionId (default = last assigned). */
    const std::string amend = trimLocal(p.value("amendGoal", std::string()));
    if (!amend.empty()) {
        phoenix::mission::MissionLifecycle *msn =
            missionByIdLocked(p.value("missionId", std::string()));
        if (msn && msn->amendGoal(amend)) {
            out["goalAmended"] = true;
            out["goal"] = msn->mission().goal;
        } else {
            out["goalAmended"] = false;
            out["warning"] = "no running mission; goal not amended";
        }
    }
    return out;
}

json CognitionAutonomyManager::configureAutonomyLoop(const json &payload) {
    std::lock_guard<std::mutex> lock(mu_);
    const json &p = payload.is_null() ? json::object() : payload;
    loopEnabled_ = p.value("enabled", loopEnabled_);
    loopIntervalSec_ = clampInt(p.value("intervalSec", loopIntervalSec_), 1, 3600);
    loopMaxStepsPerTick_ = clampInt(p.value("maxStepsPerTick", loopMaxStepsPerTick_), 1, 64);
    loopMaxChildrenPerTick_ = clampInt(
        p.value("maxChildrenPerTick", static_cast<int>(loopMaxChildrenPerTick_)), 0, 64);
    /* v8.x concurrent missions: 0 = advance ALL running missions each tick. */
    loopMaxMissionsPerTick_ = clampInt(
        p.value("maxMissionsPerTick", static_cast<int>(loopMaxMissionsPerTick_)), 0, 64);
    loopPersistEveryTicks_ = clampInt(p.value("persistEveryTicks", loopPersistEveryTicks_), 1, 10000);
    if (p.contains("deliberateMaxTokens") && p["deliberateMaxTokens"].is_number())
      loopDeliberateMaxTokens_ =
          clampInt(p["deliberateMaxTokens"].get<int>(), 16, 512);
    if (p.contains("childDeliberateMaxTokens") &&
        p["childDeliberateMaxTokens"].is_number())
      loopChildDeliberateMaxTokens_ =
          clampInt(p["childDeliberateMaxTokens"].get<int>(), 16, 512);
    if (p.contains("persistPath") && p["persistPath"].is_string()) {
        loopPersistPath_ = p["persistPath"].get<std::string>();
    }
    loopStallWarnSec_ = clampInt(
        p.value("stallWarnSec", phoenix::cfgOr<int>("autonomyLoop.stallWarnSec", 1800)),
        30, 3600);
    return json{{"ok", true},
                {"result", json{{"enabled", loopEnabled_},
                                {"intervalSec", loopIntervalSec_},
                                {"maxStepsPerTick", loopMaxStepsPerTick_},
                                {"maxChildrenPerTick", loopMaxChildrenPerTick_},
                                {"maxMissionsPerTick", loopMaxMissionsPerTick_},
                                {"persistEveryTicks", loopPersistEveryTicks_},
                                {"persistPath", loopPersistPath_}}}};
}

json CognitionAutonomyManager::startAutonomyLoop(const json &opts) {
    const bool restoreState = opts.value("restoreState", true);
    uint64_t gen = 0;
    {
        std::lock_guard<std::mutex> lock(mu_);
        if (phoenix::safety::EmergencyStop::instance().latched()) {
            return json{{"ok", false}, {"error", "emergency stop engaged: loop will not start"}};
        }
        if (!loopEnabled_) {
            return json{{"ok", false}, {"error", "autonomy loop not enabled (configure first)"}};
        }
        registerWithSafetyRegistry(); /* lifecycle begins: register with the system */
        if (loopRunning_.load(std::memory_order_acquire) &&
            !loopStop_.load(std::memory_order_acquire)) {
            return json{{"ok", true}, {"result", json{{"running", true}}}};
        }
        /* Never join: a leftover smoke iterate can sit in llama recv for
           minutes and would pin this Drogon worker (assign 60s timeout). */
        if (loopThread_.joinable()) {
            loopStop_.store(true, std::memory_order_release);
            phoenix::inference::requestAbort();
            loopThread_.detach();
        }
        gen = loopGeneration_.fetch_add(1, std::memory_order_acq_rel) + 1;
        loopStop_.store(false, std::memory_order_release);
        loopRunning_.store(true, std::memory_order_release);
    }
    /* v8.0 fix: restore OUTSIDE the manager lock.  importState() takes mu_
       itself, and calling it while holding mu_ self-deadlocks (the assign
       route wedged every drogon worker on this).  Mission assign passes
       restoreState=false so a new goal is not polluted by stale iteration. */
    nlohmann::json restored = nullptr;
    if (restoreState) {
        try {
            std::ifstream f(loopPersistPath_);
            if (f.good()) {
                nlohmann::json saved;
                f >> saved;
                restored = importState(saved);
            }
        } catch (...)
        {
            restored = json{{"ok", false}, {"error", "persist file unreadable; starting fresh"}};
        }
    }
    {
        std::lock_guard<std::mutex> lock(mu_);
        if (loopThread_.joinable()) loopThread_.detach();
        loopThread_ = std::thread([this, gen] { loopRun(gen); });
    }
    /* Assign starts the loop with restoreState=false. Persist now so a later
       start_loop / restart does not revive an older defaultMissionId. */
    if (!restoreState) {
        try {
            nlohmann::json state = exportState();
            if (!persistAutonomyStateFile(loopPersistPath_, state))
                std::cerr << "[autonomy-state] loop-start persist failed; previous file kept"
                          << std::endl;
        } catch (const std::exception &e) {
            std::cerr << "[autonomy-state] loop-start persist exception: " << e.what() << std::endl;
        } catch (...) {
            std::cerr << "[autonomy-state] loop-start persist exception" << std::endl;
        }
    }
    return json{{"ok", true},
                {"result", json{{"running", true}, {"restored", restored}}}};
}

json CognitionAutonomyManager::stopAutonomyLoop() {
    loopStop_.store(true, std::memory_order_release);
    phoenix::inference::requestAbort();
    /* Never join: the loop thread may be inside a 90 min llama recv.
       requestAbort() unblocks the client and notifies /phx/cancel.
       startAutonomyLoop detaches leftovers; only dtor joins. */
    return json{{"ok", true},
                {"result", json{{"running", loopRunning_.load(std::memory_order_acquire)},
                                {"stopping", true},
                                {"ticks", loopTickCount_.load()}}}};
}

json CognitionAutonomyManager::autonomyLoopStatus() const {
    std::lock_guard<std::mutex> lock(mu_);
    const int stage = loopStage_.load(std::memory_order_acquire);
    return json{{"ok", true},
                {"result", json{{"enabled", loopEnabled_},
                                {"running", loopRunning_.load(std::memory_order_acquire)},
                                {"intervalSec", loopIntervalSec_},
                                {"maxStepsPerTick", loopMaxStepsPerTick_},
                                {"persistEveryTicks", loopPersistEveryTicks_},
                                {"persistPath", loopPersistPath_},
                                {"tickCount", loopTickCount_.load()},
                                {"lastTickAtMs", loopLastTickAtMs_.load()},
                                {"stage", stage},
                                {"stageName", loopStageName(stage)},
                                {"stageAtMs", loopStageAtMs_.load(std::memory_order_acquire)},
                                {"stageTick", loopStageTick_.load(std::memory_order_acquire)}}}};
}

void CognitionAutonomyManager::ensureHeartbeatSession() {
    std::lock_guard<std::mutex> lock(mu_);
    const std::string id = "__autonomy_heartbeat__";
    auto it = sessions_.find(id);
    if (it != sessions_.end()) {
        it->second["shouldIterate"] = true;
        return;
    }
    nlohmann::json rec;
    rec["sessionId"] = id;
    rec["observations"] = 1;
    /* Heartbeat is not a mission and must not inherit another goal. */
    rec["seedMission"] = "autonomous loop";
    rec["lastObservedAtMs"] = nowMs();
    rec["shouldIterate"] = true;
    sessions_[id] = std::move(rec);
}

void CognitionAutonomyManager::setLoopStage(int stage) {
    loopStage_.store(stage, std::memory_order_release);
    loopStageAtMs_.store(nowMs(), std::memory_order_release);
    loopStageTick_.store(loopTickCount_.load(std::memory_order_relaxed),
                         std::memory_order_release);
}

const char *CognitionAutonomyManager::loopStageName(int stage) {
    switch (stage) {
    case 0: return "idle/sleep";
    case 1: return "deliberate";
    case 2: return "heartbeat-session";
    case 3: return "observe";
    case 4: return "iterate";
    case 5: return "persist";
    default: return "?";
    }
}

void CognitionAutonomyManager::ensureLoopWatchdog() {
    if (loopWatchdogThread_.joinable())
        return; /* already running */
    loopWatchdogStop_.store(false, std::memory_order_release);
    loopWatchdogThread_ = std::thread([this] {
        int64_t lastWarnAtMs = 0;
        while (!loopWatchdogStop_.load(std::memory_order_acquire)) {
            for (int i = 0; i < 30; ++i) {
                if (loopWatchdogStop_.load(std::memory_order_acquire)) return;
                std::this_thread::sleep_for(std::chrono::seconds(1));
            }
            if (!loopRunning_.load(std::memory_order_acquire)) continue;
            const int stage = loopStage_.load(std::memory_order_acquire);
            if (stage == 0) continue; /* sleeping between ticks is healthy */
            const int64_t entered = loopStageAtMs_.load(std::memory_order_acquire);
            const int64_t stuckMs = nowMs() - entered;
            const int64_t warnMs =
                static_cast<int64_t>(std::max(30, loopStallWarnSec_)) * 1000;
            if (stuckMs < warnMs) continue;
            if (lastWarnAtMs != 0 && nowMs() - lastWarnAtMs < 60000) continue;
            lastWarnAtMs = nowMs();
            std::cout << "[mission-stall] loop stuck in stage="
                      << loopStageName(stage) << " tick="
                      << loopStageTick_.load(std::memory_order_relaxed)
                      << " for " << (stuckMs / 1000) << "s (warn at "
                      << loopStallWarnSec_ << "s)" << std::endl;
        }
    });
}

void CognitionAutonomyManager::loopRun(uint64_t gen) {
    /* Heartbeat: the REAL autonomous loop.  Each tick runs the full
       plan/act/observe/learn cycle through iterate() - no external message
       required - and periodically persists the evolved state to disk so
       evolution is long-term. */
    if (loopGeneration_.load(std::memory_order_acquire) != gen)
        return;
    loopRunning_.store(true, std::memory_order_release);
    ensureLoopWatchdog();
    struct LoopRunningGuard {
        CognitionAutonomyManager *self;
        uint64_t gen;
        ~LoopRunningGuard() {
            if (self->loopGeneration_.load(std::memory_order_acquire) == gen)
                self->loopRunning_.store(false, std::memory_order_release);
        }
    } runningGuard{this, gen};
    /* Assign→report can finish in <50ms. If the first tick starts
       deliberating immediately it occupies --parallel 1 and the next
       ask black-holes in August main.o (slot/mutex, 90 min timeout).
       Yield so a fast complete can empty snaps and stop before any LLM. */
    for (int i = 0; i < 8; ++i) {
        if (loopStop_.load(std::memory_order_acquire) ||
            loopGeneration_.load(std::memory_order_acquire) != gen)
            return;
        std::this_thread::sleep_for(std::chrono::milliseconds(50));
    }
    auto formatRunningPressure = [this]() {
        std::lock_guard<std::mutex> lock(mu_);
        std::ostringstream os;
        os.setf(std::ios::fixed);
        os << std::setprecision(9);
        bool any = false;
        for (const auto &kv : missions_) {
            if (!kv.second.active())
                continue;
            if (any)
                os << ';';
            os << kv.first << '=' << kv.second.pressureNow();
            any = true;
        }
        if (!any)
            os << "none";
        return os.str();
    };
    while (!loopStop_.load(std::memory_order_acquire) &&
           loopGeneration_.load(std::memory_order_acquire) == gen) {
        if (phoenix::safety::EmergencyStop::instance().latched()) break;
        const int64_t tickStart = nowMs();
        setLoopStage(1);
        std::cout << "[mission-loop] tick="
                  << loopTickCount_.load(std::memory_order_relaxed)
                  << " start pressure=" << formatRunningPressure()
                  << std::endl;
        try {
            /* v8.0 mission worker: actually WORK on a Running mission via the
               gateway-registered LLM deliberator.  Runs BEFORE the iterate
               steps and OUTSIDE the manager lock (a slow LLM reply must not
               stall interject/status/E-stop).  Output accumulates in the
               mission deliverable; the human supervisor judges completion.

               Snapshot goal/deliverable/running under the lock, then call the
               LLM without holding mu_ - do NOT parse missionStatus() JSON
               through dangling temporary references. */
            if (missionDeliberator_) {
                /* v8.x concurrent missions: snapshot EVERY running mission,
                   then advance each independently (parent first, then its
                   own helper boxes).  Missions share only the serialized
                   LLM channel - their state, workspaces and pauses are
                   per-mission. */
                struct MissionSnap {
                    std::string goal;
                    std::string prior;
                    std::string id;
                    std::vector<phoenix::mission::MissionChild> helpers;
                };
                std::vector<MissionSnap> snaps;
                bool catalogedMissions = false;
                {
                    std::lock_guard<std::mutex> lock(mu_);
                    catalogedMissions = !missions_.empty();
                    if (missionEnabled_) {
                        for (const auto &kv : missions_) {
                            if (!kv.second.active()) continue;
                            const auto snap = kv.second.mission();
                            if (snap.goal.empty()) continue;
                            MissionSnap ms;
                            ms.goal = snap.goal;
                            ms.prior = snap.deliverable;
                            ms.id = snap.id;
                            ms.helpers = kv.second.children();
                            snaps.push_back(std::move(ms));
                            if (loopMaxMissionsPerTick_ > 0 &&
                                snaps.size() >=
                                    static_cast<size_t>(loopMaxMissionsPerTick_))
                                break;
                        }
                    }
                }
                /* Last mission completed: stop instead of heartbeat-iterating
                   into llama and occupying --parallel 1. Pure heartbeat
                   (no missions ever assigned) still ticks for unit tests. */
                if (catalogedMissions && snaps.empty()) {
                    bool stillRunning = false;
                    {
                        std::lock_guard<std::mutex> lock(mu_);
                        for (const auto &kv : missions_) {
                            if (kv.second.active()) {
                                stillRunning = true;
                                break;
                            }
                        }
                    }
                    if (!stillRunning) {
                        loopStop_.store(true, std::memory_order_release);
                        break;
                    }
                }
                const bool parallelMissions =
                    phoenix::cfgOr<bool>("autonomyLoop.parallelMissions", true);
                auto processParentTick = [this, gen](MissionSnap sn) {
                    if (loopStop_.load(std::memory_order_acquire) ||
                        loopGeneration_.load(std::memory_order_acquire) != gen ||
                        phoenix::safety::EmergencyStop::instance().latched() ||
                        phoenix::inference::shutdownRequested())
                        return;
                    /* Pass the FULL in-memory body.  A 6k tail window here
                       became the deliberator write-base when the workspace
                       read missed (empty-path JSON write).  That rewrote
                       deliverable.md as 6000+chunk and dropped the head.
                       Prompt clipping stays inside the deliberator. */
                    bool paused = false;
                    {
                        std::lock_guard<std::mutex> lock(mu_);
                        auto pit = missionPauseTicks_.find(sn.id);
                        if (pit != missionPauseTicks_.end() && pit->second > 0) {
                            --pit->second;
                            paused = true;
                        }
                    }
                    if (paused) return;
                    {
                        std::lock_guard<std::mutex> lock(mu_);
                        auto live = missions_.find(sn.id);
                        if (live == missions_.end() || !live->second.active())
                            return;
                    }
                    if (loopStop_.load(std::memory_order_acquire) ||
                        phoenix::inference::blockLowPriorityGenerates().load(
                            std::memory_order_acquire))
                        return;
                    std::string work;
                    const int64_t parentWorkT0 = nowMs();
                    try {
                        work = missionDeliberator_(
                            sn.goal, sn.prior, loopDeliberateMaxTokens_, sn.id);
                    } catch (...) {
                        /* A throwing deliberator used to vanish into this
                           catch and looked exactly like a dead loop. */
                        std::cout << "[mission-loop] deliberator EXCEPTION id="
                                  << sn.id << std::endl;
                        work.clear();
                    }
                    {
                        const int64_t dt = nowMs() - parentWorkT0;
                        std::lock_guard<std::mutex> lock(mu_);
                        auto live = missions_.find(sn.id);
                        if (live != missions_.end() && dt > 0)
                            live->second.noteWorkMs(
                                static_cast<uint64_t>(dt));
                    }
                    if (work.empty()) return;
                    if (loopStop_.load(std::memory_order_acquire) ||
                        phoenix::safety::EmergencyStop::instance().latched() ||
                        phoenix::inference::shutdownRequested())
                        return;
                    if (work.rfind("[loop-pause:", 0) == 0) {
                        const auto close = work.find(']', 12);
                        int n = 0;
                        try {
                            n = std::stoi(work.substr(12, close - 12));
                        } catch (...) {
                            n = 0;
                        }
                        std::lock_guard<std::mutex> lock(mu_);
                        missionPauseTicks_[sn.id] = std::max(0, n);
                    } else if (!phoenix::mission::isMissionMetaReply(work)) {
                        appendMissionDeliverable(
                            nlohmann::json{{"text", work}, {"missionId", sn.id}});
                    }
                };
                auto processHelperBoxes = [this, gen](MissionSnap &sn) {
                    if (sn.helpers.empty()) return;
                    sn.helpers.erase(
                        std::remove_if(
                            sn.helpers.begin(), sn.helpers.end(),
                            [](const phoenix::mission::MissionChild &b) {
                                return b.done;
                            }),
                        sn.helpers.end());
                    size_t budget = sn.helpers.size();
                    if (loopMaxChildrenPerTick_ > 0)
                        budget = std::min(budget,
                                          static_cast<size_t>(loopMaxChildrenPerTick_));
                    for (size_t n = 0; n < budget; ++n) {
                        if (loopStop_.load(std::memory_order_acquire) ||
                            loopGeneration_.load(std::memory_order_acquire) != gen ||
                            phoenix::inference::shutdownRequested() ||
                            phoenix::inference::blockLowPriorityGenerates().load(
                                std::memory_order_acquire))
                            break;
                        const size_t idx = (childRoundRobin_ + n) % sn.helpers.size();
                        const auto &box = sn.helpers[idx];
                        /* Fair selection: a fresh-task box runs the SAME
                           goal from an EMPTY workspace, with no parent
                           draft merged in, so its work time is comparable
                           to a fresh parent run. */
                        const bool freshChild = phoenix::cfgOr<bool>(
                            "mission.childFreshTask", false);
                        std::string childGoal = box.goal;
                        if (freshChild) childGoal = sn.goal;
                        if (childGoal.empty()) childGoal = sn.goal;
                        const std::string childPrior =
                            freshChild ? std::string() : sn.prior;
                        const std::string childScope = sn.id + "/children/" + box.id;
                        try {
                            /* Child continues the parent draft, then we
                               merge only the new span. Voiding boxWork
                               made replicate a no-op for evolution. */
                            const int64_t childWorkT0 = nowMs();
                            const std::string boxWork = missionDeliberator_(
                                childGoal, childPrior, loopChildDeliberateMaxTokens_,
                                childScope);
                            {
                                const int64_t dt = nowMs() - childWorkT0;
                                if (dt > 0) {
                                    std::lock_guard<std::mutex> lock(mu_);
                                    auto live = missions_.find(sn.id);
                                    if (live != missions_.end())
                                        live->second.noteChildWorkMs(
                                            box.id, static_cast<uint64_t>(dt));
                                }
                            }
                            const std::string root = phoenix::resolveConfig<std::string>(
                                "mission.workspaceDir",
                                std::string("./runtime_store/mission_workspace"),
                                "AI_MISSION_WORKSPACE");
                            const auto childRd = phoenix::mission::workspaceExecute(
                                root, childScope,
                                nlohmann::json{{"action", "read"},
                                               {"path", "deliverable.md"}});
                            const auto parentRd = phoenix::mission::workspaceExecute(
                                root, sn.id,
                                nlohmann::json{{"action", "read"},
                                               {"path", "deliverable.md"}});
                            std::string childBody = childRd.value("ok", false)
                                ? childRd.value("content", std::string())
                                : boxWork;
                            std::string parentBody = parentRd.value("ok", false)
                                ? parentRd.value("content", std::string())
                                : sn.prior;
                            /* A fresh child skips the parent merge, so its own
                               deliverable must accumulate every tick.  Before
                               this, only the last reply was visible to the
                               auto-verdict and a 250-char tick could never
                               reach mission.autoChildDoneChars. */
                            if (freshChild && !boxWork.empty()) {
                              std::string cur = childRd.value("ok", false)
                                                    ? childRd.value(
                                                          "content", std::string())
                                                    : std::string();
                              if (cur.size() > 200000)
                                cur = cur.substr(cur.size() - 100000);
                              if (!cur.empty() && cur.back() != '\n')
                                cur.push_back('\n');
                              const std::string next = cur + boxWork;
                              const auto wr =
                                  phoenix::mission::workspaceExecute(
                                      root, childScope,
                                      nlohmann::json{{"action", "write"},
                                                     {"path", "deliverable.md"},
                                                     {"content", next}});
                              if (wr.value("ok", false)) childBody = next;
                            }
                            /* Autonomous box verdict from the measured
                               deliverable: when a helper's document reaches
                               a configured letter count, mark it finished
                               without a human call and without asking the
                               model to emit {"done":true}.  The count is the
                               selection-relevant property, not the model's
                               self-report. */
                            {
                                const int autoDoneChars = phoenix::cfgOr<int>(
                                    "mission.autoChildDoneChars", 0);
                                if (autoDoneChars > 0 && !box.done) {
                                    const size_t childChars =
                                        phoenix::mission::deliverableInformationChars(
                                            childBody);
                                    if (static_cast<int>(childChars) >=
                                        autoDoneChars) {
                                        const auto md = markMissionChildDone(
                                            nlohmann::json{{"missionId", sn.id},
                                                           {"childId", box.id}});
                                        if (md.value("ok", false))
                                            std::cout << "[auto-child-done] mission="
                                                      << sn.id << " child=" << box.id
                                                      << " chars=" << childChars
                                                      << std::endl;
                                    }
                                }
                            }
                            if (!freshChild &&
                                childBody.size() > parentBody.size()) {
                                const std::string kept =
                                    phoenix::mission::keepUniqueContinuation(
                                        childBody, parentBody);
                                if (kept.size() >= 24 &&
                                    !phoenix::mission::isMissionMetaReply(kept)) {
                                    const std::string edited =
                                        phoenix::mission::joinDeliverableText(
                                            parentBody, kept);
                                    phoenix::mission::workspaceExecute(
                                        root, sn.id,
                                        nlohmann::json{{"action", "write"},
                                                       {"path", "deliverable.md"},
                                                       {"content", edited}});
                                    appendMissionDeliverable(
                                        nlohmann::json{{"text", kept},
                                                       {"missionId", sn.id}});
                                }
                            }
                        } catch (...) {
                        }
                    }
                    childRoundRobin_ += budget;
                };
                if (parallelMissions && snaps.size() > 1) {
                    std::vector<std::future<void>> futures;
                    futures.reserve(snaps.size());
                    for (const auto &sn : snaps) {
                        futures.push_back(std::async(
                            std::launch::async, [this, &processParentTick, snap = sn]() {
                                processParentTick(snap);
                            }));
                    }
                    for (auto &f : futures) f.get();
                    for (auto &sn : snaps) processHelperBoxes(sn);
                } else {
                    for (auto &sn : snaps) {
                        /* NOT std::move: processParentTick takes the snap by
                           value; moving here left sn.helpers empty and
                           processHelperBoxes below returned instantly -
                           helper boxes (incl. summoned external-model boxes)
                           never got a tick in the serial path. */
                        processParentTick(sn);
                        processHelperBoxes(sn);
                    }
                }
            }
            setLoopStage(2);
            ensureHeartbeatSession();
            /* Short draft: skip observe/iterate so the next deliberator
               tick is not pinned behind AGI/tool work. File-edit already
               wrote; the heartbeat must come back for a second body. */
            bool skipIterateForDraft = false;
            {
                std::lock_guard<std::mutex> lock(mu_);
                if (missionEnabled_) {
                    for (const auto &kv : missions_) {
                        if (!kv.second.active())
                            continue;
                        const auto &body = kv.second.mission().deliverable;
                        if (body.size() < 1200 ||
                            phoenix::mission::looksLikeOnesJunk(body) ||
                            phoenix::mission::looksLikeRewriteInstructionEcho(
                                body)) {
                            skipIterateForDraft = true;
                            break;
                        }
                    }
                }
            }
            if (!skipIterateForDraft) {
            /* While a mission is producing text, keep iterate() light so the
               RDK CPU stays available for llama-server.  Pure autonomy (no
               mission) still uses the configured maxStepsPerTick. */
            int steps = loopMaxStepsPerTick_;
            {
                std::lock_guard<std::mutex> lock(mu_);
                if (missionEnabled_) {
                    for (const auto &kv : missions_) {
                        if (kv.second.active()) {
                            steps = std::min(steps, 1);
                            break;
                        }
                    }
                }
            }
            nlohmann::json iterPayload = nlohmann::json::object();
            nlohmann::json world = nlohmann::json::object();
            nlohmann::json observePayload = nlohmann::json::object();
            nlohmann::json observeWorld = nlohmann::json::object();
            bool doObserve = false;
            {
                std::lock_guard<std::mutex> lock(mu_);
                if (missionEnabled_) {
                    for (const auto &kv : missions_) {
                        if (!kv.second.active()) continue;
                        const auto snap = kv.second.mission();
                        iterPayload["missionId"] = snap.id;
                        iterPayload["sessionId"] = "mission:" + snap.id;
                        iterPayload["contextTag"] = "mission:" + snap.id;
                        const std::string health =
                            phoenix::mission::inspectDeliverableHealth(
                                snap.deliverable, snap.goal);
                        const char *fact =
                            phoenix::mission::contradictedOperationalFact(
                                snap.deliverable, snap.goal);
                        nlohmann::json contrad = nlohmann::json::array();
                        if (fact) contrad.push_back(std::string(fact));
                        /* Same recent window family as infer, not goal[:400].
                           A pin-only file is not a draft to observe. */
                        const bool pinOnly =
                            phoenix::mission::deliverableIsOnlyPin(
                                snap.deliverable, snap.goal);
                        std::string recent = snap.deliverable;
                        if (recent.size() > 4000)
                            recent = recent.substr(recent.size() - 4000);
                        if (!pinOnly && !recent.empty())
                            iterPayload["userPrompt"] = recent;
                        else if (!pinOnly && !health.empty())
                            iterPayload["userPrompt"] = health;
                        nlohmann::json agenda = nlohmann::json::object();
                        agenda["contradictions"] = contrad;
                        agenda["shouldReflect"] =
                            !contrad.empty() || !health.empty();
                        if (!health.empty())
                            agenda["openQuestions"] = nlohmann::json::array(
                                {"revise the draft where it conflicts with "
                                 "operating facts"});
                        observePayload = nlohmann::json{
                            {"sessionId", "mission:" + snap.id},
                            {"contextTag", "mission:" + snap.id},
                            {"reasoningAgenda", agenda},
                            {"worldUncertainty",
                             contrad.empty() ? 0.35 : 0.75}};
                        observeWorld = nlohmann::json{
                            {"evidenceCount", snap.deliverable.size()},
                            {"recentDraftChars", recent.size()}};
                        if (!iterPayload.value("userPrompt", std::string()).empty())
                            observePayload["userPrompt"] =
                                iterPayload["userPrompt"];
                        doObserve = true;
                        break;
                    }
                }
            }
            if (!doObserve) {
                /* No running mission this tick: stay on the heartbeat
                   bucket.  An empty iterate used to train chat:anonymous
                   or the first shouldIterate session (foreign goal/chat). */
                iterPayload["sessionId"] = "__autonomy_heartbeat__";
                iterPayload["contextTag"] = "chat:__autonomy_heartbeat__";
                iterPayload["memoryKind"] = "chat";
            }
            if (doObserve) {
                setLoopStage(3);
                observe(observePayload, observeWorld);
            }
            setLoopStage(4);
            for (int step = 0; step < steps; ++step) {
                if (loopStop_.load(std::memory_order_acquire) ||
                    loopGeneration_.load(std::memory_order_acquire) != gen)
                    break;
                iterate(iterPayload, world);
            }
            }
        } catch (...) {
            /* the loop must never die from one bad tick - but it must SAY
               so; a silent catch here cost a 4h baseline once. */
            std::cout << "[mission-loop] tick EXCEPTION at stage="
                      << loopStageName(loopStage_.load(std::memory_order_acquire))
                      << std::endl;
        }
        loopTickCount_.fetch_add(1, std::memory_order_relaxed);
        loopLastTickAtMs_.store(nowMs(), std::memory_order_relaxed);
        setLoopStage(5);
        if (loopTickCount_.load(std::memory_order_relaxed) % loopPersistEveryTicks_ == 0) {
            try {
                nlohmann::json state = exportState();
                if (!persistAutonomyStateFile(loopPersistPath_, state))
                    std::cerr << "[autonomy-state] tick persist failed; previous file kept"
                              << std::endl;
            } catch (const std::exception &e) {
                std::cerr << "[autonomy-state] tick persist exception: " << e.what() << std::endl;
            } catch (...) {
                std::cerr << "[autonomy-state] tick persist exception" << std::endl;
            }
        }
        const int64_t elapsed = nowMs() - tickStart;
        /* 150-char closer-cut / file-edit is not "written". Keep ticking
           until report/complete; deliv>=80 is not a health signal. */
        bool draftIncomplete = false;
        {
            std::lock_guard<std::mutex> lock(mu_);
            if (missionEnabled_) {
                for (const auto &kv : missions_) {
                    if (!kv.second.active())
                        continue;
                    const auto &body = kv.second.mission().deliverable;
                    if (body.size() < 1200 ||
                        phoenix::mission::looksLikeOnesJunk(body) ||
                        phoenix::mission::looksLikeRewriteInstructionEcho(
                            body)) {
                        draftIncomplete = true;
                        break;
                    }
                }
            }
        }
        const int64_t intervalMs = draftIncomplete
            ? std::min<int64_t>(1000, static_cast<int64_t>(loopIntervalSec_) * 1000)
            : static_cast<int64_t>(loopIntervalSec_) * 1000;
        const int64_t sleepMs = std::max<int64_t>(50, intervalMs - elapsed);
        std::cout << "[mission-loop] tick="
                  << (loopTickCount_.load(std::memory_order_relaxed) - 1)
                  << " done elapsed=" << elapsed << "ms sleep=" << sleepMs
                  << "ms draftIncomplete=" << (draftIncomplete ? 1 : 0)
                  << " pressure=" << formatRunningPressure()
                  << std::endl;
        setLoopStage(0);
        for (int64_t slept = 0;
             slept < sleepMs && !loopStop_.load(std::memory_order_acquire) &&
             loopGeneration_.load(std::memory_order_acquire) == gen;
             slept += 50) {
            std::this_thread::sleep_for(std::chrono::milliseconds(50));
        }
    }
}

json CognitionAutonomyManager::composePrompt(const json &payload) {
    std::lock_guard<std::mutex> lock(mu_);
    std::string userPrompt = payload.value("userPrompt", std::string());
    bool includeMemory = payload.value("includeMemory", true);
    std::string composed = promptComposer_.compose(userPrompt, includeMemory);
    return json{{"ok", true},
                {"result", json{{"prompt", composed},
                                 {"messages", promptComposer_.composeMessages(userPrompt, includeMemory)}}}};
}

/**
 * Ingest a MixedModalPacket, convert it to a SemanticUnit, and buffer the raw packet.
 * The packet is also registered in the channel registry when it carries a source.
 */
json CognitionAutonomyManager::ingestMixedModalPacket(const json &payload) {
    std::lock_guard<std::mutex> lock(mu_);
    auto packet = phoenix::io::MixedModalPacket::fromJson(payload);
    const size_t targetDim = payload.value("targetDim", static_cast<size_t>(64));
    const std::string contentHint = payload.value("contentHint", std::string());
    auto unit = phoenix::io::MixedModalConceptBridge::encode(packet, targetDim, contentHint);
    inputBuffer_.push(packet);
    if (!packet.source.empty()) {
        channelRegistry_.registerSource(packet.source, packet.mimeType);
    }
    return json{{"ok", true},
                {"result", json{{"packet", packet.toJson()},
                                 {"semanticUnit", unit.toJson()},
                                 {"conceptBridge", phoenix::io::MixedModalConceptBridge::status()}}}};
}

/**
 * Pretrain the persistent speech concept model from an audio packet and transcript.
 * Returns whether alignment was updated and persisted.
 */
json CognitionAutonomyManager::pretrainSpeechConcept(const json &payload) {
    std::lock_guard<std::mutex> lock(mu_);
    if (!payload.contains("audio") || !payload["audio"].is_object()) {
        return json{{"ok", false}, {"error", "missing audio packet"}};
    }
    const auto audio = phoenix::io::MixedModalPacket::fromJson(payload["audio"]);
    const std::string transcript = payload.value("transcript", std::string());
    const size_t targetDim = payload.value("targetDim", static_cast<size_t>(64));
    const bool trained = phoenix::io::MixedModalConceptBridge::pretrainSpeech(audio, transcript, targetDim);
    return json{{"ok", trained}, {"result", phoenix::io::MixedModalConceptBridge::status()}};
}

/**
 * Convert a SemanticUnit to a target-modality MixedModalPacket and enqueue it.
 */
json CognitionAutonomyManager::emitMixedModalOutput(const json &payload) {
    std::lock_guard<std::mutex> lock(mu_);
    if (!payload.contains("semanticUnit") || !payload["semanticUnit"].is_object()) {
        return json{{"ok", false}, {"error", "missing semanticUnit"}};
    }
    const auto unit = phoenix::multimodal::SemanticUnit::fromJson(payload["semanticUnit"]);
    const auto target = phoenix::io::MixedModalPacket::stringToModality(payload.value("targetModality", std::string("text")));
    if (target == phoenix::io::MixedModalModality::Unknown) {
        return json{{"ok", false}, {"error", "unknown target modality"}};
    }
    auto packet = phoenix::io::MixedModalConceptBridge::decode(unit, target, payload.value("source", std::string()));
    outputQueue_.push(packet);
    return json{{"ok", true}, {"result", packet.toJson()}};
}

/**
 * Drain up to `max` outbound mixed-modal packets (0 = all) and return them as JSON.
 */
json CognitionAutonomyManager::drainMixedModalOutputs(const json &payload) {
    std::lock_guard<std::mutex> lock(mu_);
    size_t max = payload.value("max", 0);
    auto packets = outputQueue_.drain(max);
    nlohmann::json arr = nlohmann::json::array();
    for (const auto &p : packets) arr.push_back(p.toJson());
    return json{{"ok", true}, {"result", arr}};
}

DatasetCatalogManager::DatasetCatalogManager() {
    filePath_ = "doc/external_dataset_index.json";
    load();
}

std::string DatasetCatalogManager::nowIso() {
    auto tp = std::chrono::system_clock::now();
    auto t = std::chrono::system_clock::to_time_t(tp);
    std::tm tm{};
#ifdef _WIN32
    localtime_s(&tm, &t);
#else
    localtime_r(&t, &tm);
#endif
    std::ostringstream oss;
    oss << std::put_time(&tm, "%Y-%m-%dT%H:%M:%S");
    return oss.str();
}

void DatasetCatalogManager::load() {
    std::lock_guard<std::mutex> lock(mu_);
    namespace fs = std::filesystem;
    if (!fs::exists(filePath_)) {
        catalog_ = json{{"activeDataset", ""},
                        {"datasets", json::array()},
                        {"internalCorpus", json{{"testsDir", "tests"}, {"robotsDir", "robots"}, {"sampleCount", 0}}},
                        {"cleaningProfile", json{{"enabled", true}, {"maxChars", 2048}, {"removeControlChars", true}, {"normalizeSpace", true}, {"dropIllegalUtf8", true}}},
                        {"collection", json{{"lastCollectAt", ""}, {"lastSources", json::array()}, {"lastAdded", 0}}},
                        {"updatedAt", nowIso()}};
        return;
    }
    try {
        std::ifstream in(filePath_);
        in >> catalog_;
        if (!catalog_.is_object()) {
            catalog_ = json{{"activeDataset", ""}, {"datasets", json::array()}, {"updatedAt", nowIso()}};
        }
        if (!catalog_.contains("datasets") || !catalog_["datasets"].is_array()) {
            catalog_["datasets"] = json::array();
        }
        if (!catalog_.contains("internalCorpus") || !catalog_["internalCorpus"].is_object()) {
            catalog_["internalCorpus"] = json{{"testsDir", "tests"}, {"robotsDir", "robots"}, {"sampleCount", 0}};
        }
        if (!catalog_.contains("cleaningProfile") || !catalog_["cleaningProfile"].is_object()) {
            catalog_["cleaningProfile"] = json{{"enabled", true}, {"maxChars", 2048}, {"removeControlChars", true}, {"normalizeSpace", true}, {"dropIllegalUtf8", true}};
        }
        if (!catalog_.contains("collection") || !catalog_["collection"].is_object()) {
            catalog_["collection"] = json{{"lastCollectAt", ""}, {"lastSources", json::array()}, {"lastAdded", 0}};
        }
    } catch (...) {
        catalog_ = json{{"activeDataset", ""},
                        {"datasets", json::array()},
                        {"internalCorpus", json{{"testsDir", "tests"}, {"robotsDir", "robots"}, {"sampleCount", 0}}},
                        {"cleaningProfile", json{{"enabled", true}, {"maxChars", 2048}, {"removeControlChars", true}, {"normalizeSpace", true}, {"dropIllegalUtf8", true}}},
                        {"collection", json{{"lastCollectAt", ""}, {"lastSources", json::array()}, {"lastAdded", 0}}},
                        {"updatedAt", nowIso()}};
    }
}

void DatasetCatalogManager::persist() const {
    namespace fs = std::filesystem;
    fs::create_directories(fs::path(filePath_).parent_path());
    std::ofstream out(filePath_);
    out << catalog_.dump(2);
}

json DatasetCatalogManager::status() const {
    std::lock_guard<std::mutex> lock(mu_);
    return json{{"ok", true},
                {"result", json{{"file", filePath_},
                                 {"activeDataset", catalog_.value("activeDataset", std::string())},
                                 {"datasetCount", catalog_.contains("datasets") && catalog_["datasets"].is_array() ? (int)catalog_["datasets"].size() : 0},
                                 {"updatedAt", catalog_.value("updatedAt", std::string())}}}};
}

json DatasetCatalogManager::list() const {
    std::lock_guard<std::mutex> lock(mu_);
    return json{{"ok", true},
                {"result", json{{"file", filePath_},
                                 {"activeDataset", catalog_.value("activeDataset", std::string())},
                                 {"datasets", catalog_.value("datasets", json::array())},
                                 {"internalCorpus", catalog_.value("internalCorpus", json::object())},
                                 {"cleaningProfile", catalog_.value("cleaningProfile", json::object())},
                                 {"collection", catalog_.value("collection", json::object())},
                                 {"omittedByDefault", true},
                                 {"note", "large datasets are external-indexed and not vendored in repository"}}}};
}

json DatasetCatalogManager::registerDataset(const json &payload) {
    std::string id = payload.value("id", std::string());
    std::string uri = payload.value("uri", std::string());
    if (id.empty() || uri.empty()) {
        return json{{"ok", false}, {"error", "id and uri required"}};
    }

    std::lock_guard<std::mutex> lock(mu_);
    json item{{"id", id},
              {"uri", uri},
              {"checksum", payload.value("checksum", std::string())},
              {"size", payload.value("size", std::string())},
              {"domain", payload.value("domain", std::string("general"))},
              {"registeredAt", nowIso()}};

    bool updated = false;
    for (auto &x : catalog_["datasets"]) {
        if (x.is_object() && x.value("id", std::string()) == id) {
            x = item;
            updated = true;
            break;
        }
    }
    if (!updated) catalog_["datasets"].push_back(item);

    if (catalog_.value("activeDataset", std::string()).empty()) {
        catalog_["activeDataset"] = id;
    }
    catalog_["updatedAt"] = nowIso();
    persist();
    return json{{"ok", true},
                {"result", json{{"file", filePath_},
                                 {"activeDataset", catalog_.value("activeDataset", std::string())},
                                 {"datasets", catalog_.value("datasets", json::array())},
                                 {"internalCorpus", catalog_.value("internalCorpus", json::object())},
                                 {"cleaningProfile", catalog_.value("cleaningProfile", json::object())},
                                 {"collection", catalog_.value("collection", json::object())},
                                 {"omittedByDefault", true},
                                 {"note", "large datasets are external-indexed and not vendored in repository"}}}};
}

json DatasetCatalogManager::activate(const json &payload) {
    std::string id = payload.value("id", std::string());
    if (id.empty()) {
        return json{{"ok", false}, {"error", "id required"}};
    }

    std::lock_guard<std::mutex> lock(mu_);
    bool exists = false;
    for (const auto &x : catalog_["datasets"]) {
        if (x.is_object() && x.value("id", std::string()) == id) {
            exists = true;
            break;
        }
    }
    if (!exists) {
        return json{{"ok", false}, {"error", "dataset not found"}};
    }
    catalog_["activeDataset"] = id;
    catalog_["updatedAt"] = nowIso();
    persist();
    return json{{"ok", true},
                {"result", json{{"file", filePath_},
                                 {"activeDataset", catalog_.value("activeDataset", std::string())},
                                 {"datasets", catalog_.value("datasets", json::array())},
                                 {"internalCorpus", catalog_.value("internalCorpus", json::object())},
                                 {"cleaningProfile", catalog_.value("cleaningProfile", json::object())},
                                 {"collection", catalog_.value("collection", json::object())},
                                 {"omittedByDefault", true},
                                 {"note", "large datasets are external-indexed and not vendored in repository"}}}};
}

json DatasetCatalogManager::updateCleaningProfile(const json &payload) {
    std::lock_guard<std::mutex> lock(mu_);
    auto &cp = catalog_["cleaningProfile"];
    cp["enabled"] = payload.value("enabled", cp.value("enabled", true));
    cp["maxChars"] = clampInt(payload.value("maxChars", cp.value("maxChars", 2048)), 128, 65536);
    cp["removeControlChars"] = payload.value("removeControlChars", cp.value("removeControlChars", true));
    cp["normalizeSpace"] = payload.value("normalizeSpace", cp.value("normalizeSpace", true));
    cp["dropIllegalUtf8"] = payload.value("dropIllegalUtf8", cp.value("dropIllegalUtf8", true));
    catalog_["updatedAt"] = nowIso();
    persist();
    return json{{"ok", true},
                {"result", json{{"file", filePath_},
                                 {"activeDataset", catalog_.value("activeDataset", std::string())},
                                 {"datasets", catalog_.value("datasets", json::array())},
                                 {"internalCorpus", catalog_.value("internalCorpus", json::object())},
                                 {"cleaningProfile", catalog_.value("cleaningProfile", json::object())},
                                 {"collection", catalog_.value("collection", json::object())},
                                 {"omittedByDefault", true},
                                 {"note", "large datasets are external-indexed and not vendored in repository"}}}};
}

json DatasetCatalogManager::collectData(const json &payload) {
    std::lock_guard<std::mutex> lock(mu_);
    json sources = payload.value("sources", json::array({"tests", "robots", "external-index"}));
    if (!sources.is_array()) {
        sources = json::array({"tests", "robots", "external-index"});
    }
    int estimatedAdded = 0;
    for (const auto &s : sources) {
        if (!s.is_string()) continue;
        const std::string name = s.get<std::string>();
        if (name == "tests") estimatedAdded += 40;
        else if (name == "robots") estimatedAdded += 120;
        else if (name == "external-index") estimatedAdded += 500;
    }
    auto &ic = catalog_["internalCorpus"];
    ic["sampleCount"] = ic.value("sampleCount", 0) + estimatedAdded;
    catalog_["collection"] = json{{"lastCollectAt", nowIso()}, {"lastSources", sources}, {"lastAdded", estimatedAdded}};
    catalog_["updatedAt"] = nowIso();
    persist();
    return json{{"ok", true}, {"result", json{{"added", estimatedAdded}, {"catalog", catalog_}}}};
}

json DatasetCatalogManager::governance() const {
    std::lock_guard<std::mutex> lock(mu_);
    const auto &ic = catalog_["internalCorpus"];
    const auto &datasets = catalog_["datasets"];
    return json{{"ok", true},
                {"result", json{{"activeDataset", catalog_.value("activeDataset", std::string())},
                                 {"internalSmallDataset", ic},
                                 {"externalLargeDatasets", datasets},
                                 {"cleaningProfile", catalog_.value("cleaningProfile", json::object())},
                                 {"collection", catalog_.value("collection", json::object())}}}};
}

} // namespace autonomy
