// Auto-generated from main.cpp
// Segment: class_SparkArray
// Original lines: 11390-11765

class SparkArray : public ISparkArray {
public:
  SparkArray(std::shared_ptr<ControllerPoolBase> pool,
             std::shared_ptr<ShardManager> shards,
             const json &options = json::object())
      : pool_(std::move(pool)), shards_(std::move(shards)) {
    auto personaOptions = options.value("personaForest", json::object());
    auto personaFactory =
        module_mount::ModuleRegistry::instance().personaForestAveragerFactory();
    if (personaFactory)
      personaForest_ = personaFactory(personaOptions);
    else
      personaForest_ = std::make_shared<PersonaForestAverager>(personaOptions);

    groupId_ = options.value("groupId", std::string("G1"));
    rfInstances_ = std::max(
        1,
        std::min(32, options.value("rfInstances", options.value("numAI", 7))));
    std::vector<std::string> available;
    if (options.contains("groupIds") && options["groupIds"].is_array() &&
        !options["groupIds"].empty()) {
      for (auto &gid : options["groupIds"]) {
        if (!gid.is_string())
          continue;
        auto vec = pool_->listControllersInGroup(gid.get<std::string>());
        available.insert(available.end(), vec.begin(), vec.end());
      }
    }
    if (available.empty())
      available = pool_->listControllersInGroup(groupId_);
    auto wantedRaw =
        options.contains("numAI")
            ? options["numAI"].get<int>()
            : (options.contains("groupSize") ? options["groupSize"].get<int>()
                                             : 7);
    int wanted = std::max(1, wantedRaw);
    int numAI = std::max(
        1, std::min((int)available.size() ? (int)available.size() : wanted,
                    wanted));
    layers_ = json::array();
    for (int i = 0; i < numAI; i++) {
      if (i >= (int)available.size())
        break;
      layers_.push_back(json{{"name", groupId_ + ":a" + std::to_string(i + 1)},
                             {"controllers", json::array({available[i]})},
                             {"strategy", "max"}});
    }
    if (options.contains("layers") && options["layers"].is_array() &&
        !options["layers"].empty()) {
      layers_ = json::array();
      for (auto &layer : options["layers"]) {
        json next = layer;
        if (!next.contains("strategy"))
          next["strategy"] = "max";
        layers_.push_back(next);
      }
    }
    defaultBudget_ = normalizeBudget(options.value("budget", json()));
  }

  json getLayers() const override { return layers_; }

  void updateLayers(const json &layers) override {
    if (!layers.is_array() || layers.empty())
      throw std::runtime_error("layers must be a non-empty array");
    for (auto &layer : layers) {
      if (!layer.contains("name") || !layer.contains("controllers") ||
          !layer["controllers"].is_array()) {
        throw std::runtime_error("invalid layer specification");
      }
    }
    layers_ = json::array();
    for (auto &layer : layers) {
      json next = layer;
      if (!next.contains("strategy"))
        next["strategy"] = "max";
      layers_.push_back(next);
    }
  }

  json dispatch(const json &payload,
                const json &options = json::object()) override {
    std::string text = payload.value("text", "");
    // Perturbation variants and the request text are re-embedded once per
    // controller per layer below; cache by text so repeats across
    // controllers/layers reuse the same embedding instead of recomputing it.
    std::unordered_map<std::string, std::vector<float>> embCache;
    auto emb = [&](const std::string &s) -> const std::vector<float> & {
      auto it = embCache.find(s);
      if (it != embCache.end())
        return it->second;
      return embCache.emplace(s, textToMiniEmbedding(s, 64)).first->second;
    };
    auto requestEmbedding = emb(text);
    auto variants = buildVariants(text, options.value("perturbations", 0));
    const bool diverseControllers = options.value("diverseControllers", false);
    json layers =
        options.value("multiLayer", true)
            ? layers_
            : json::array({layers_.empty() ? json::object() : layers_[0]});
    if (options.contains("numAI") && options["numAI"].is_number()) {
      int cap = std::max(1, options["numAI"].get<int>());
      json trimmed = json::array();
      for (int i = 0; i < (int)layers.size() && i < cap; i++)
        trimmed.push_back(layers[i]);
      layers = trimmed;
    }
    auto budget = mergeBudgets(defaultBudget_,
                               normalizeBudget(options.value(
                                   "budget", payload.value("budget", json()))));

    json layerResults = json::array();
    std::vector<json> peerViews;
    std::vector<std::string> activeControllers;
    int controllerOrdinal = 0;

    /* v8.3 exchange: the agents (controllers) get a peer round - after each
       answers independently, the top views are shared as a blackboard and
       every agent synthesizes a final answer.  The aggregate reply is then
       the best SYNTHESIS (not a token-vote deletion).  exchangeRounds=1
       keeps the legacy independent-vote behaviour. */
    const bool allowZeroExchange = phoenix::cfgOr<bool>(
        "spark.gnnScheduler.allowZeroExchange", false);
    const int requestedExchange = options.value("exchangeRounds", 2);
    const int exchangeRounds =
        allowZeroExchange ? std::max(0, requestedExchange)
                          : std::max(1, requestedExchange);

    auto callRespond = [&](const std::string &controllerName,
                           const json &nextPayload) {
      return pool_->respondByName(controllerName, nextPayload);
    };

    for (auto &layer : layers) {
      json controllers = json::array();
      for (auto &controllerSpec : layer.value("controllers", json::array())) {
        std::string controllerName =
            controllerSpec.is_string()
                ? controllerSpec.get<std::string>()
                : controllerSpec.value("name",
                                       controllerSpec.value("controller", ""));
        if (controllerName.empty()) {
          controllers.push_back(
              json{{"controller", ""}, {"error", "invalid-controller"}});
          continue;
        }
        if (std::find(activeControllers.begin(), activeControllers.end(),
                      controllerName) == activeControllers.end())
          activeControllers.push_back(controllerName);
        int weight = 1;
        if (controllerSpec.is_object()) {
          auto w = controllerSpec.value("weight", controllerSpec.value("w", 1));
          weight = std::max(1, std::min(8, w));
        }
        /* Candidate-only per-controller deterministic perturbation: controller
           1 keeps the request; later controllers get successive buildVariants
           texts.  This gives the 7 shared-state controllers different inputs
           without pretending they have independent long-term graphs. */
        std::string controllerText = text;
        if (diverseControllers && !variants.empty() && controllerOrdinal > 0)
          controllerText =
              variants[static_cast<size_t>(controllerOrdinal - 1) %
                       variants.size()];
        ++controllerOrdinal;
        std::string weightedText =
            weight <= 1 ? controllerText : std::string();
        if (weight > 1) {
          for (int i = 0; i < weight; i++) {
            if (i)
              weightedText += " ";
            weightedText += controllerText;
          }
        }

        json nextPayload = payload;
        nextPayload["text"] = weightedText;
        if (budget)
          nextPayload["budget"] = *budget;

        json baseResult;
        try {
          baseResult = callRespond(controllerName, nextPayload);
        } catch (const std::exception &e) {
          shards_->recordFailure(controllerName);
          controllers.push_back(
              json{{"controller", controllerName}, {"error", e.what()}});
          continue;
        }
        double affinity =
            cosineSim(requestEmbedding, emb(baseResult.value("reply", "")));
        shards_->record(controllerName, requestEmbedding,
                        baseResult.value("reply", ""),
                        baseResult.value("latency", 0));
        json variantResults = json::array();
        for (auto &variant : variants) {
          json vrPayload = payload;
          vrPayload["text"] = variant;
          if (budget)
            vrPayload["budget"] = *budget;
          try {
            auto vr = callRespond(controllerName, vrPayload);
            double vAffinity =
                cosineSim(emb(variant), emb(vr.value("reply", "")));
            variantResults.push_back(json{
                {"text", variant}, {"response", vr}, {"affinity", vAffinity}});
          } catch (const std::exception &e) {
            variantResults.push_back(
                json{{"text", variant}, {"error", e.what()}});
          }
        }
        controllers.push_back(json{{"controller", controllerName},
                                   {"base", baseResult},
                                   {"affinity", affinity},
                                   {"variants", variantResults}});
        peerViews.push_back(json{{"controller", controllerName},
                                 {"reply", baseResult.value("reply", "")},
                                 {"affinity", affinity}});
      }
      layerResults.push_back(json{{"layer", layer.value("name", "")},
                                  {"controllers", controllers}});
    }

    /* v8.3 exchange round: share the top peer views as a blackboard and let
       every agent answer once more, synthesizing instead of deleting words.
       Bounded: blackboard <= 1200 chars, top-3 peers, one extra call per
       agent.  The blackboard is appended AFTER the request text so the
       request itself never gets lost. */
    std::vector<json> round2;
    if (exchangeRounds >= 2 && !peerViews.empty()) {
      std::sort(peerViews.begin(), peerViews.end(),
                [](const json &a, const json &b) {
                  return a.value("affinity", 0.0) > b.value("affinity", 0.0);
                });
      std::string blackboard;
      int shown = 0;
      for (const auto &pv : peerViews) {
        const std::string rep = pv.value("reply", "");
        if (rep.empty())
          continue;
        /* Salad quarantine: a peer that recalled contaminated memory
           answers with collapsed prose; putting it on the blackboard
           poisons every synthesis prompt below. */
        if (phoenix::mission::looksLikeCollapsedProse(rep))
          continue;
        if (shown >= 3)
          break;
        std::string piece = rep;
        if (piece.size() > 300)
          piece = piece.substr(0, 300);
        blackboard += "- " + pv.value("controller", std::string()) + ": " + piece + "\n";
        ++shown;
        if (blackboard.size() >= 1200)
          break;
      }
      if (!blackboard.empty()) {
        std::string exchangePrompt =
            text + "\n\n[Peer views on this request]\n" + blackboard +
            "\nSynthesize: give your final integrated answer. Do not repeat "
            "the peer views verbatim; produce the best combined result.\n";
        for (const auto &controllerSpec : activeControllers) {
          try {
            json r2Payload = payload;
            r2Payload["text"] = exchangePrompt;
            if (budget)
              r2Payload["budget"] = *budget;
            auto r2 = callRespond(controllerSpec, r2Payload);
            const std::string r2Reply = r2.value("reply", "");
            if (r2Reply.empty())
              continue;
            if (phoenix::mission::looksLikeCollapsedProse(r2Reply))
              continue;
            const double r2Aff = cosineSim(requestEmbedding,
                                           emb(r2Reply));
            shards_->record(controllerSpec, requestEmbedding, r2Reply,
                            r2.value("latency", 0));
            round2.push_back(json{{"controller", controllerSpec},
                                  {"reply", r2Reply},
                                  {"affinity", r2Aff},
                                  {"latency", r2.value("latency", 0)}});
          } catch (const std::exception &) {
            /* a failing peer must not break the synthesis round */
          }
        }
      }
    }

    const std::string aggregateMode =
        options.value("aggregateMode", std::string("affinity"));
    const double overlapMin =
        phoenix::cfgOr<double>("spark.gnnScheduler.overlapMin", 0.0);
    const bool includeExtraCandidates =
        options.value("includeExtraCandidates", false);
    const bool dedupeCandidates = options.value("dedupeCandidates", false);
    auto aggregate = aggregateResults(
        layerResults, payload, requestEmbedding, round2, exchangeRounds,
        aggregateMode, includeExtraCandidates, dedupeCandidates);
    recordHistory(payload, aggregate, layerResults);
    return json{{"aggregate", aggregate}, {"layers", layerResults}};
  }

  json dispatchBig(const json &payload, const json &options) override {
    int rounds = std::max(
        1, std::min(10, options.value("bigRounds",
                                      options.value("bigSparkRounds", 1))));
    json history = json::array();
    json current = payload;
    std::string originalText = payload.value("text", "");
    for (int i = 0; i < rounds; i++) {
      auto r = dispatch(current, options);
      history.push_back(r);
      std::string reply =
          r.value("aggregate", json::object()).value("reply", "");
      if (reply.empty())
        break;
      std::string combined = originalText + "\n" + reply;
      if (combined.size() > 4000)
        combined = combined.substr(combined.size() - 4000);
      current["text"] = combined;
    }
    json last = history.empty()
                    ? json{{"aggregate", nullptr}, {"layers", json::array()}}
                    : history.back();
    last["rounds"] = history;
    return last;
  }

  const std::vector<json> &history() const override { return history_; }

private:
  struct RouteMetric {
    uint64_t calls{0};
    uint64_t errors{0};
    uint64_t totalMs{0};
    uint64_t maxMs{0};
    uint64_t lastMs{0};
  };

  std::shared_ptr<ControllerPoolBase> pool_;
  std::shared_ptr<ShardManager> shards_;
  std::string groupId_{"G1"};
  int rfInstances_{7};
  json layers_ = json::array();
  std::shared_ptr<IPersonaForestAverager> personaForest_;
  std::optional<json> defaultBudget_;
  std::vector<json> history_;

  json aggregateResults(const json &layerResults, const json &payload,
                        const std::vector<float> &requestEmbedding,
                        const std::vector<json> &round2 = {},
                        int exchangeRounds = 2,
                        const std::string &aggregateMode = "affinity",
                        bool includeExtraCandidates = false,
                        bool dedupeCandidates = false) {
    std::unordered_map<std::string, double> tokenVotes;
    const double overlapMin =
        phoenix::cfgOr<double>("spark.gnnScheduler.overlapMin", 0.0);
    std::string overlapReply;
    double bestOverlap = -1.0;
    double bestOverlapAff = -1.0;
    std::vector<std::string> candidateReplies;
    std::unordered_set<std::string> seenReplies;
    json extraCandidates = json::array();
    std::vector<double> rfScores;
    rfScores.reserve((size_t)rfInstances_);
    std::unordered_set<std::string> stop{
        "the", "a",  "an", "is",   "are", "was",  "were", "and",  "or",
        "to",  "of", "in", "on",   "for", "with", "that", "this", "it",
        "as",  "be", "by", "from", "at",  "we",   "you",  "i"};
    auto requestText = payload.value("text", "");
    auto inputTok = tokenize(requestText);
    json transformerCandidates =
        payload.value("sparkTransformerCandidates", json::array());
    int voteBudget = std::max(
        1, rfInstances_ + std::min(8, (int)transformerCandidates.size()));
    if (includeExtraCandidates)
      voteBudget = std::max(
          voteBudget, 1 + (int)transformerCandidates.size() + 64);
    int used = 0;
    int gnnUsed = 0;
    int transformerUsed = 0;
    int variantUsed = 0;

    auto scoreAndVoteReply = [&](const std::string &reply, double affinity,
                                 double latency, double affinityWeight,
                                 double latencyWeight, double overlapWeight,
                                 double scoreBoost) {
      if (dedupeCandidates && !seenReplies.insert(reply).second)
        return;
      candidateReplies.push_back(reply);
      auto replyTok = tokenize(reply);
      std::unordered_set<std::string> setReply(replyTok.begin(),
                                               replyTok.end());
      int hit = 0;
      for (auto &w : inputTok) {
        if (setReply.count(w))
          hit++;
      }
      double overlap =
          inputTok.empty()
              ? 0.0
              : (double)hit / std::max(1.0, (double)inputTok.size());
      double latencyNorm = clamp01(1.0 - std::max(0.0, latency) / 2000.0);
      if (aggregateMode == "overlap" &&
          (overlap > bestOverlap + 1e-12 ||
           (std::fabs(overlap - bestOverlap) <= 1e-12 &&
            affinity > bestOverlapAff))) {
        bestOverlap = overlap;
        bestOverlapAff = affinity;
        overlapReply = reply;
      }
      double score = affinityWeight * clamp01((affinity + 1.0) * 0.5) +
                     latencyWeight * latencyNorm + overlapWeight * overlap;
      score = clamp01(score * std::max(0.1, scoreBoost));
      rfScores.push_back(score);
      if (used < voteBudget) {
        used++;
        double weight = std::max(0.05, score);
        for (auto &t : replyTok) {
          if (t.size() < 2 || t.size() > 24)
            continue;
          if (stop.count(t))
            continue;
          tokenVotes[t] += weight;
        }
      }
    };

    std::string bestRound1Reply;
    double bestRound1Aff = -1.0;
    for (auto &layer : layerResults) {
      for (auto &controller : layer.value("controllers", json::array())) {
        if (!controller.contains("base"))
          continue;
        auto base = controller["base"];
        if (!base.contains("reply"))
          continue;
        double affinity = controller.value("affinity", 0.0);
        std::string reply = base.value("reply", "");
        if (reply.empty())
          continue;
        double latency = std::max(0.0, base.value("latency", 0.0));
        scoreAndVoteReply(reply, affinity, latency, 0.55, 0.25, 0.20, 1.0);
        gnnUsed++;
        if (affinity > bestRound1Aff) {
          bestRound1Aff = affinity;
          bestRound1Reply = reply;
        }
        if (includeExtraCandidates) {
          const std::string cname =
              controller.value("controller", std::string());
          for (const auto &variant : controller.value("variants", json::array())) {
            if (!variant.is_object())
              continue;
            const auto &vr = variant.value("response", json::object());
            std::string vreply = vr.value("reply", std::string());
            if (vreply.empty())
              continue;
            const double vlat = std::max(0.0, vr.value("latency", 0.0));
            const double vaff =
                cosineSim(requestEmbedding, textToMiniEmbedding(vreply, 64));
            scoreAndVoteReply(vreply, vaff, vlat, 0.55, 0.25, 0.20, 0.95);
            extraCandidates.push_back(
                json{{"reply", vreply},
                     {"affinity", vaff},
                     {"source", "variant:" + cname}});
            variantUsed++;
          }
        }
      }
    }

    if (transformerCandidates.is_array()) {
      for (auto &candidate : transformerCandidates) {
        if (!candidate.is_object())
          continue;
        std::string reply = candidate.value("reply", "");
        if (reply.empty())
          continue;
        double latency = std::max(0.0, candidate.value("latency", 0.0));
        double affinity =
            candidate.contains("affinity") && candidate["affinity"].is_number()
                ? candidate["affinity"].get<double>()
                : cosineSim(requestEmbedding, textToMiniEmbedding(reply, 64));
        scoreAndVoteReply(reply, affinity, latency, 0.60, 0.20, 0.20, 1.10);
        transformerUsed++;
        if (includeExtraCandidates) {
          extraCandidates.push_back(
              json{{"reply", reply},
                   {"affinity", affinity},
                   {"source",
                    "transformer:" +
                        candidate.value("source", std::string("transformer"))}});
        }
      }
    }

    /* v8.3 synthesis round votes with a slight boost; the best synthesis
       becomes the aggregate reply (exchange output, not token deletion). */
    std::string bestReply = bestRound1Reply;
    std::string chosen = std::string();
    double bestAff = bestRound1Aff;
    for (const auto &r2 : round2) {
      const std::string rep = r2.value("reply", "");
      if (rep.empty())
        continue;
      const double aff = r2.value("affinity", 0.0);
      const double lat = std::max(0.0, r2.value("latency", 0.0));
      scoreAndVoteReply(rep, aff, lat, 0.60, 0.20, 0.20, 1.05);
      if (aff > bestAff) {
        bestAff = aff;
        bestReply = rep;
        chosen = r2.value("controller", std::string());
      }
    }

    if (includeExtraCandidates) {
      for (const auto &c : extraCandidates) {
        const std::string rep = c.value("reply", std::string());
        const double aff = c.value("affinity", 0.0);
        if (rep.empty())
          continue;
        if (aff > bestAff) {
          bestAff = aff;
          bestReply = rep;
          chosen = c.value("source", std::string("extra"));
        }
      }
    }

    const std::string affinityReply = bestReply;
    const std::string affinityChosen = chosen;
    if (aggregateMode == "overlap") {
      if (!overlapReply.empty() && bestOverlap >= overlapMin) {
        bestReply = overlapReply;
        chosen.clear();
      } else if (overlapMin > 0.0) {
        bestReply = "I need more context to respond.";
        chosen.clear();
      }
    }
    /* Candidate-only vote ensemble: tokenVotes is already built from every
       base/transformer/round-2 candidate.  Pick the candidate with the highest
       average vote support (vote tokens per unique candidate token) rather
       than affinity-argmax.  Default remains affinity so production behavior
       is unchanged. */
    std::string voteReply = affinityReply;
    double voteBest = -1.0;
    for (const auto &rep : candidateReplies) {
      auto toks = tokenize(rep);
      std::unordered_set<std::string> uniq;
      double sum = 0.0;
      for (const auto &t : toks) {
        if (t.size() < 2 || t.size() > 24)
          continue;
        auto it = tokenVotes.find(t);
        if (it != tokenVotes.end()) {
          sum += it->second;
          uniq.insert(t);
        }
      }
      const double support =
          uniq.empty() ? 0.0 : sum / static_cast<double>(uniq.size());
      if (support > voteBest) {
        voteBest = support;
        voteReply = rep;
      }
    }
    if (aggregateMode == "vote" && voteBest >= 0.0) {
      bestReply = voteReply;
      chosen.clear();
    }

    std::vector<std::pair<std::string, double>> ranked;
    ranked.reserve(tokenVotes.size());
    for (auto &kv : tokenVotes)
      ranked.push_back(kv);
    std::sort(ranked.begin(), ranked.end(),
              [](const auto &a, const auto &b) { return a.second > b.second; });
    if (ranked.size() > 24)
      ranked.resize(24);

    /* v8.3 clean human-readable annotation (the old
       gnn_transformer_rf_stage3|rf=... token list polluted graphContext). */
    std::ostringstream ann;
    ann << "spark-exchange|rounds=" << exchangeRounds
        << "|agents=" << (round2.empty() ? 0 : (int)round2.size())
        << "|gnn=" << gnnUsed << "|transformer=" << transformerUsed;
    if (!chosen.empty())
      ann << "|chosen=" << chosen;
    ann << "|top:";
    int topShown = 0;
    for (size_t i = 0; i < ranked.size() && topShown < 8; i++) {
      if (topShown)
        ann << ' ';
      ann << ranked[i].first;
      topShown++;
    }
    std::string annotation = ann.str();
    if (annotation.size() > 512)
      annotation.resize(512);

    double conf = 0.0;
    if (!rfScores.empty()) {
      for (double s : rfScores)
        conf += s;
      conf /= (double)rfScores.size();
    }

    json topTokens = json::array();
    for (auto &p : ranked)
      topTokens.push_back(json{{"token", p.first}, {"vote", p.second}});

    return json{{"annotation", annotation},
                {"confidence", conf},
                {"reply", bestReply},
                {"chosen", chosen},
                {"affinityChosen", affinityChosen},
                {"affinityReply", affinityReply},
                {"voteReply", voteReply},
                {"voteSupport", voteBest},
                {"aggregateMode", aggregateMode},
                {"exchangeRounds", exchangeRounds},
                {"method", "spark-exchange-ensemble"},
                {"rfInstances", rfInstances_},
                {"voteBudget", voteBudget},
                {"gnnSignals", gnnUsed},
                {"transformerSignals", transformerUsed},
                {"variantSignals", variantUsed},
                {"candidatePoolSize", (int)candidateReplies.size()},
                {"includeExtraCandidates", includeExtraCandidates},
                {"dedupeCandidates", dedupeCandidates},
                {"topTokens", topTokens}};
  }

  void recordHistory(const json &payload, const json &aggregate,
                     const json &layerResults) {
    history_.push_back(json{
        {"ts",
         (int64_t)std::chrono::system_clock::now().time_since_epoch().count()},
        {"request", json{{"text", payload.value("text", "")},
                         {"sessionId", payload.value("sessionId", "")}}},
        {"aggregate", aggregate},
        {"layers", layerResults}});
    if (history_.size() > 100)
      history_.erase(history_.begin());
  }
};
