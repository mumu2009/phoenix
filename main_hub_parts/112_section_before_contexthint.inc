// Auto-generated from main.cpp
// Segment: section_before_ContextHint
// Original lines: 13884-14002

    if (config_.httpLog)
      std::cout << "[chat] " << provider << " start baseUrl=" << baseUrl
                << " model=" << model << " timeoutMs=" << timeoutMs << std::endl;
    out["provider"] = provider;
    try {
      std::string selectedModel = trimCopy(model);
      if (selectedModel.empty())
        selectedModel = provider;
      out["model"] = selectedModel;

      // If the gateway already prepended the context hint to the user text
      // (via applyContextHintToText), split it out so llama_proxy can inject it
      // as a system prompt rather than duplicating it inside the user message.
      std::string contextHintText;
      std::string prompt = text;
      if (!text.empty()) {
        const std::string prefix = "[Context hint ";
        if (text.compare(0, prefix.size(), prefix) == 0) {
          auto wrapperEnd = text.find(']', prefix.size());
          if (wrapperEnd != std::string::npos) {
            auto summaryEnd = text.find("]\n", wrapperEnd);
            if (summaryEnd != std::string::npos) {
              contextHintText =
                  text.substr(wrapperEnd + 1, summaryEnd - wrapperEnd);
              prompt = text.substr(summaryEnd + 2);
            }
          }
        }
      }

      size_t maxContextChars = static_cast<size_t>(
          phoenix::cfgOr<int>("context.maxContextChars", 65536));
      std::string cappedGraphContext = graphContext;
      if (cappedGraphContext.size() > maxContextChars) {
        size_t start = cappedGraphContext.size() - (maxContextChars - 25);
        auto nl = cappedGraphContext.find('\n', start);
        if (nl != std::string::npos)
          start = nl + 1;
        // Make sure we start at a valid UTF-8 code-point boundary, otherwise
        // the resulting prompt can contain invalid multi-byte sequences and
        // nlohmann::json::dump() will throw a type_error.316.
        while (start < cappedGraphContext.size() &&
               (static_cast<unsigned char>(cappedGraphContext[start]) & 0xC0) == 0x80) {
          ++start;
        }
        cappedGraphContext =
            std::string("... [context truncated]\n") + cappedGraphContext.substr(start);
      }

      if (contextHintText.empty() && !cappedGraphContext.empty())
        prompt = cappedGraphContext + (text.empty() ? std::string()
                                                    : std::string("\n") + text);

      // Ensure the prompt is valid UTF-8 so nlohmann::json can dump it without
      // throwing a type_error.316 in the middle of the request.
      auto sanitizeUtf8 = [](const std::string &s) -> std::string {
        std::string out;
        out.reserve(s.size());
        size_t i = 0;
        while (i < s.size()) {
          unsigned char c = static_cast<unsigned char>(s[i]);
          size_t len = 1;
          if (c >= 0xC0 && c <= 0xDF) len = 2;
          else if (c >= 0xE0 && c <= 0xEF) len = 3;
          else if (c >= 0xF0 && c <= 0xF7) len = 4;
          else if (c >= 0x80) { out.push_back('?'); ++i; continue; }
          if (i + len > s.size()) { out.push_back('?'); ++i; continue; }
          bool valid = true;
          for (size_t j = 1; j < len; ++j) {
            unsigned char cb = static_cast<unsigned char>(s[i + j]);
            if ((cb & 0xC0) != 0x80) { valid = false; break; }
          }
          if (valid) {
            out.append(s, i, len);
            i += len;
          } else {
            out.push_back('?');
            ++i;
          }
        }
        return out;
      };
      prompt = sanitizeUtf8(prompt);

      json options = json{{"num_predict", std::max(1, maxTokens)}};
      if (inferenceOptions.is_object() && !inferenceOptions.empty()) {
        for (auto it = inferenceOptions.begin(); it != inferenceOptions.end(); ++it) {
          if (it.value().is_number())
            options[it.key()] = it.value();
        }
      }
      json payload = {
          {"model", selectedModel},
          {"stream", false},
          {"messages",
           json::array({json{{"role", "user"}, {"content", prompt}}})},
          {"options", options}};
      if (!contextHintText.empty())
        payload["contextHint"] = sanitizeUtf8(contextHintText);

      auto endpoint = trimCopy(baseUrl);
      if (endpoint.empty())
        endpoint = "http://127.0.0.1:8080";

      // Parse endpoint: http://host:port
      std::string host = "127.0.0.1";
      int port = 8080;
      {
        std::string ep = endpoint;
        if (ep.substr(0, 7) == "http://") ep = ep.substr(7);
        auto col = ep.find(':');
        if (col != std::string::npos) {
          host = ep.substr(0, col);
          port = std::stoi(ep.substr(col + 1));
        } else {
          host = ep;
          port = 80;
        }
      }

      std::string bodyStr = payload.dump();
      std::ostringstream httpReq;
      httpReq << "POST /api/chat HTTP/1.1\r\n"
              << "Host: " << host << ":" << port << "\r\n"
              << "Content-Type: application/json\r\n"
              << "Content-Length: " << bodyStr.size() << "\r\n"
              << "Connection: close\r\n"
              << "\r\n"
              << bodyStr;
      std::string reqStr = httpReq.str();

      // Synchronous TCP send/recv using Winsock with full connect() timeout
      std::string rawResponse;
      {
        WSADATA wsa;
        WSAStartup(MAKEWORD(2,2), &wsa);
        SOCKET sock = socket(AF_INET, SOCK_STREAM, IPPROTO_TCP);
        if (sock == INVALID_SOCKET) {
          out["ok"] = false; out["error"] = provider + " socket create failed"; out["reply"] = "";
          return out;
        }
        int timeoutVal = std::max(1000, timeoutMs);

        struct sockaddr_in addr{};
        addr.sin_family = AF_INET;
        addr.sin_port = htons(static_cast<unsigned short>(port));
        inet_pton(AF_INET, host.c_str(), &addr.sin_addr);

        // Non-blocking connect with select() timeout so connect() never hangs forever
        ioctl_arg_t nonblk = 1;
        ioctlsocket(sock, FIONBIO, &nonblk);
        int cr = connect(sock, (struct sockaddr*)&addr, sizeof(addr));
        bool connected = false;
        if (cr == SOCKET_ERROR &&
            (WSAGetLastError() == WSAEWOULDBLOCK || WSAGetLastError() == EINPROGRESS)) {
          fd_set wfds;
          FD_ZERO(&wfds);
          FD_SET(sock, &wfds);
          struct timeval tv;
          tv.tv_sec  = timeoutVal / 1000;
          tv.tv_usec = (timeoutVal % 1000) * 1000;
          if (select((int)sock + 1, nullptr, &wfds, nullptr, &tv) == 1) {
            int err = 0; sockopt_len_t errlen = sizeof(err);
            getsockopt(sock, SOL_SOCKET, SO_ERROR, (char*)&err, &errlen);
            connected = (err == 0);
          }
        } else if (cr == 0) {
          connected = true;
        }
        if (!connected) {
          closesocket(sock);
          out["ok"] = false;
          int lastErr = WSAGetLastError();
          out["error"] = provider + " connect failed to " + host + ":" + std::to_string(port) +
                         " (err=" + std::to_string(lastErr) + ")";
          out["reply"] = "";
          if (config_.httpLog)
            std::cout << "[chat] " << provider << " connect failed " << host << ":" << port
                      << " err=" << lastErr << std::endl;
          return out;
        }
        // Restore blocking mode and set send/recv timeouts
        ioctl_arg_t blk = 0;
        ioctlsocket(sock, FIONBIO, &blk);
#ifndef _WIN32
        {
          struct timeval tv;
          tv.tv_sec = timeoutVal / 1000;
          tv.tv_usec = (timeoutVal % 1000) * 1000;
          setsockopt(sock, SOL_SOCKET, SO_RCVTIMEO, &tv, sizeof(tv));
          setsockopt(sock, SOL_SOCKET, SO_SNDTIMEO, &tv, sizeof(tv));
        }
#else
        setsockopt(sock, SOL_SOCKET, SO_RCVTIMEO, (const char*)&timeoutVal, sizeof(timeoutVal));
        setsockopt(sock, SOL_SOCKET, SO_SNDTIMEO, (const char*)&timeoutVal, sizeof(timeoutVal));
#endif

        int sent = 0;
        while (sent < (int)reqStr.size()) {
          int n = send(sock, reqStr.c_str() + sent, (int)reqStr.size() - sent, 0);
          if (n <= 0) break;
          sent += n;
        }
        char buf[4096];
        while (true) {
          int n = recv(sock, buf, sizeof(buf), 0);
          if (n <= 0) break;
          rawResponse.append(buf, n);
        }
        closesocket(sock);
      }

      // Split HTTP response: headers + body
      auto hdrEnd = rawResponse.find("\r\n\r\n");
      std::string httpBody;
      int httpStatus = 0;
      if (hdrEnd != std::string::npos) {
        httpBody = rawResponse.substr(hdrEnd + 4);
        // Parse status line: HTTP/1.1 200 OK
        auto sp1 = rawResponse.find(' ');
        if (sp1 != std::string::npos) {
          auto sp2 = rawResponse.find(' ', sp1 + 1);
          try { httpStatus = std::stoi(rawResponse.substr(sp1 + 1, sp2 - sp1 - 1)); } catch(...) {}
        }
        // Handle chunked transfer encoding
        if (rawResponse.find("Transfer-Encoding: chunked") != std::string::npos ||
            rawResponse.find("transfer-encoding: chunked") != std::string::npos) {
          std::string decoded;
          size_t pos = 0;
          while (pos < httpBody.size()) {
            auto crlf = httpBody.find("\r\n", pos);
            if (crlf == std::string::npos) break;
            size_t chunkSize = 0;
            try { chunkSize = std::stoul(httpBody.substr(pos, crlf - pos), nullptr, 16); } catch(...) { break; }
            if (chunkSize == 0) break;
            pos = crlf + 2;
            if (pos + chunkSize > httpBody.size()) break;
            decoded.append(httpBody, pos, chunkSize);
            pos += chunkSize + 2;
          }
          httpBody = decoded;
        }
      } else if (!rawResponse.empty()) {
        httpBody = rawResponse;
        httpStatus = 200;
      }

      if (httpStatus < 200 || httpStatus >= 300) {
        out["ok"] = false;
        out["status"] = httpStatus;
        out["error"] = provider + " bad status " + std::to_string(httpStatus);
        out["reply"] = "";
        if (config_.httpLog)
          std::cout << "[chat] " << provider << " bad status=" << httpStatus
                    << " body=" << httpBody.substr(0, 200) << std::endl;
        return out;
      }

      json doc = json::parse(httpBody, nullptr, false);
      if (doc.is_discarded()) {
        out["ok"] = false;
        out["error"] = provider + " invalid json";
        out["reply"] = "";
        return out;
      }

      std::string reply;
      if (doc.contains("message") && doc["message"].is_object() &&
          doc["message"].contains("content") &&
          doc["message"]["content"].is_string())
        reply = doc["message"]["content"].get<std::string>();
      else if (doc.contains("response") && doc["response"].is_string())
        reply = doc["response"].get<std::string>();

      out["ok"] = !reply.empty();
      out["reply"] = reply;
      if (config_.httpLog)
        std::cout << "[chat] " << provider << " replyLen=" << reply.size() << " ok=" << out["ok"]
                  << std::endl;
      return out;
    } catch (const std::exception &e) {
      out["ok"] = false;
      out["error"] = std::string("exception: ") + e.what();
      out["reply"] = "";
      if (config_.httpLog)
        std::cout << "[chat] " << provider << " exception=" << e.what() << std::endl;
      return out;
    } catch (...) {
      out["ok"] = false;
      out["error"] = provider + " unknown error";
      out["reply"] = "";
      if (config_.httpLog)
        std::cout << "[chat] " << provider << " unknown exception" << std::endl;
      return out;
    }
  }

  // Split backend only (patched llama-server with /phx/*).  Stock
  // /v1/chat/completions text path has been removed.
  int llamaMaxParallelSlots() const {
    return phoenix::instance::liveLlamaUsers();
  }

  /* Interactive-chat sampling floors.  The emotion stack modulates chat
     sampling but its neutral output ships ZERO penalties, and the unit
     sampler degenerates at emotion-base temperature (0.7) without
     anti-repetition pressure (observed: token salad "a1go entertain2").
     Missions solved this with mission.* bases + penalty floors
     (applyEmotionSampling: "penalties are FLOORS, never dragged below
     base"); chat gets the same safety net here.  Emotion may still raise
     penalties or move temperature within [min,max] — only the naked
     zero-penalty / over-hot corner is removed. */
  void applyChatSamplingFloors(nlohmann::json &opts) {
    if (!opts.is_object())
      opts = nlohmann::json::object();
    /* A/B on the unit loop (clean 1k-char chat prompt, penalties on):
       0.70 -> salad; 0.45 -> answer then instruction-echo drift; 0.25 ->
       coherent ("The capital of France is Paris.").  This model+pipeline
       needs LOW temperature for chat; emotion may still push arousal, so
       cap hard at 0.40. */
    double tMin = phoenix::cfgOr<double>("chat.minTemperature", 0.15);
    double tMax = phoenix::cfgOr<double>("chat.maxTemperature", 0.40);
    if (!std::isfinite(tMin)) tMin = 0.15;
    if (!std::isfinite(tMax)) tMax = 0.40;
    tMin = std::max(0.15, tMin);
    tMax = std::min(0.40, tMax);
    if (tMin > tMax) {
      tMin = 0.15;
      tMax = 0.40;
    }
    double tDef = phoenix::cfgOr<double>("chat.temperature", 0.30);
    if (!std::isfinite(tDef)) tDef = 0.30;
    tDef = std::max(tMin, std::min(tMax, tDef));
    double t = opts.value("temperature", tDef);
    if (!std::isfinite(t))
      t = tDef;
    opts["temperature"] = std::max(tMin, std::min(tMax, t));
    const double pDef = phoenix::cfgOr<double>("chat.topP", 0.90);
    double p = opts.value("top_p", pDef);
    if (!std::isfinite(p))
      p = pDef;
    opts["top_p"] = std::max(0.50, std::min(0.95, p));
    const double fBase = phoenix::cfgOr<double>("chat.frequencyPenalty", 0.35);
    opts["frequency_penalty"] =
        std::max(fBase, opts.value("frequency_penalty", 0.0));
    const double prBase = phoenix::cfgOr<double>("chat.presencePenalty", 0.15);
    opts["presence_penalty"] =
        std::max(prBase, opts.value("presence_penalty", 0.0));
    const double rBase = phoenix::cfgOr<double>("chat.repeatPenalty", 1.18);
    opts["repeat_penalty"] = std::max(rBase, opts.value("repeat_penalty", 1.0));
    if (!opts.contains("repeat_last_n") || !opts["repeat_last_n"].is_number())
      opts["repeat_last_n"] = phoenix::cfgOr<int>("chat.repeatLastN", 512);
    std::cout << "[gateway] chat sampling temperature="
              << opts["temperature"].get<double>()
              << " top_p=" << opts["top_p"].get<double>() << std::endl;
  }

  json callLlamaCppBackend(const std::string &text,
                           const std::string &graphContext, int maxTokens,
                           const json &inferenceOptions) {
    /* v10.1: honor main.inference.llamaUseSplitBackend.  This function used to
       call llamaSplitChat unconditionally, so the config key that selects the
       text-only path was silently ignored and every request went through the
       /phx split endpoints.  Those endpoints decode on the shared llama_context
       from API threads; that is the path that produced the llama-server
       0xC0000005 crashes.
       v10.2 FIX: the "text-only" branch here used to be
         `return chatWithLlamaCpp(text, ...)`
       which re-enters the very function that had just claimed a llama slot.
       Every recursion level took ANOTHER slot; after maxSlots levels the call
       failed with `llama-slot-busy` and no request ever reached the server
       (symptom: nvidia-smi 1% SM, llama-server "all slots are idle", mission
       ticks silently producing nothing).  The text path is now a real client
       call to the stock /completion endpoint (llamaTextChat), which is what
       this branch was always meant to be. */
    const bool splitBackend =
        phoenix::cfgOr<bool>("main.inference.llamaUseSplitBackend", true);
    /* v10.2: when unit rows are present, route through the /phx/generate split
       path even if the active research profile disabled llamaUseSplitBackend
       (main.inference.splitWhenUnits; default false = unchanged behaviour).
       Unit rows only matter when the server can consume them as positions. */
    const bool splitWhenUnits = phoenix::resolveConfig<bool>(
        "main.inference.splitWhenUnits", false, "AI_SPLIT_WHEN_UNITS");
    /* A1: "unit rows exist" means at least one packet carries rows, not just a
       non-empty unit array (missions also attach text-only packets).  Routing
       rule is the pure, unit-tested helper in inference_unit_pipeline.hpp. */
    const bool unitsPresent =
        phoenix::inference::unitOptionsHaveRows(inferenceOptions);
    const bool useSplitPath = phoenix::inference::shouldRouteUnitsToSplit(
        splitBackend, splitWhenUnits, unitsPresent);
    int timeoutMs = config_.llamaCppRequestTimeoutMs;
    if (inferenceOptions.is_object() &&
        inferenceOptions.contains("timeoutMs") &&
        inferenceOptions["timeoutMs"].is_number_integer()) {
      timeoutMs = std::max(1000, inferenceOptions["timeoutMs"].get<int>());
    }
    /* Short user ask (≤32 tokens) must not inherit the 90 min mission
       llama timeout. Long generate (mission / autonomy / maxTokens>32 /
       deliberateMaxTokens≥64) keeps the caller budget. */
    if (!phoenix::v7::keepCallerGenerateBudget(maxTokens, inferenceOptions)) {
      int cap = phoenix::v7::shortGenerateTimeoutMs(maxTokens);
      try {
        cap = phoenix::cfgOr<int>("chat.generateTimeoutMs", cap);
      } catch (...) {
      }
      cap = std::max(15000, std::min(cap, 120000));
      timeoutMs = std::min(timeoutMs, cap);
    }
    if (config_.llamaCppBaseUrl.empty()) {
      return json{{"ok", false}, {"error", "llamaCppBaseUrl not configured"},
                  {"provider", "llamacpp"}};
    }
    if (!useSplitPath) {
      json rt = phoenix::v7::llamaTextChat(
          config_.llamaCppBaseUrl, timeoutMs, config_.llamaCppModel, text,
          graphContext, maxTokens, inferenceOptions);
      /* v10.1 signal-trace fix: row-bearing requests (media matrix rows, A4
         meme rows, GNN rows) used to be dropped here with NO log and NO
         counter - the trace showed unitOptionsHaveRows()=true,
         poolPayloadUnitRows()=0 and zero [io-matrix] lines, i.e. the signal
         was produced and then silently discarded before the model.  The text
         endpoint has no row field, so routing must be made explicit: keep the
         legacy text path (flag-safe), but count the loss and mark the reply so
         a caller/audit can see that rows never left the gateway.  Enable
         main.inference.splitWhenUnits / AI_SPLIT_WHEN_UNITS=1 to route them. */
      if (unitsPresent) {
        static std::atomic<std::uint64_t> rowsNotRouted{0};
        const std::uint64_t seq = rowsNotRouted.fetch_add(1) + 1;
        std::cerr << "[io-matrix] rows-not-routed=1 split_backend="
                  << (splitBackend ? 1 : 0) << " split_when_units="
                  << (splitWhenUnits ? 1 : 0)
                  << " action=drop-do-not-send count=" << seq << std::endl;
        /* v10.1: surface the loss in window5/status, not only stderr. */
        phoenix::ui_status::recordRowsNotRouted();
        rt["rowsNotRouted"] = true;
        rt["rowsDropReason"] = "split-backend-off";
      }
      if (config_.httpLog)
        std::cout << "[chat] llamacpp(text) ok=" << rt.value("ok", false)
                  << " replyLen=" << rt.value("reply", std::string()).size()
                  << std::endl;
      return rt;
    }
    json r = phoenix::v7::llamaSplitChat(
        config_.llamaCppBaseUrl, timeoutMs, config_.llamaCppModel, text,
        graphContext, maxTokens, inferenceOptions);
    if (config_.httpLog)
      std::cout << "[chat] llamacpp(split) ok=" << r.value("ok", false)
                << " replyLen=" << r.value("reply", std::string()).size()
                << std::endl;
    return r;
  }

  json chatWithLlamaCpp(const std::string &text,
                        const std::string &graphContext, int maxTokens,
                        const json &inferenceOptions = json::object()) {
    /* v8.x A2-4 priority: interactive chat outranks mission ticks.  A
       mission request sets lowPriority and waits while chat callers are
       queued; chat callers always take a slot directly. */
    const bool lowPriority =
        inferenceOptions.is_object() &&
        inferenceOptions.value("lowPriority", false);
    /* Interactive chat snapshots AFTER last-tick abort drains: inFlight=0,
       /phx/cancel idle, and the llama slot free. Snapshotting first let
       the leftover mission-deliberate abort empty the first ask.
       Mission ticks keep the pre-call epoch so requestAbort still
       unblocks them. */
    uint64_t llamaEpoch = phoenix::inference::currentAbortEpoch();
    if (lowPriority &&
        phoenix::inference::blockLowPriorityGenerates().load(
            std::memory_order_acquire)) {
      return json{{"ok", false},
                  {"error", "mission-complete"},
                  {"provider", "llamacpp"}};
    }
    if (!lowPriority)
      llamaChatWaiters_.fetch_add(1, std::memory_order_relaxed);
    struct NotifyOnExit {
      std::condition_variable &cv;
      ~NotifyOnExit() { cv.notify_all(); }
    } notify{llamaSlotCv_};
    {
      std::unique_lock<std::mutex> slotLock(llamaSlotMu_);
      if (!lowPriority)
        llamaChatWaiters_.fetch_sub(1, std::memory_order_relaxed);
      if (lowPriority &&
          phoenix::inference::blockLowPriorityGenerates().load(
              std::memory_order_acquire)) {
        return json{{"ok", false},
                    {"error", "mission-complete"},
                    {"provider", "llamacpp"}};
      }
      if (lowPriority) {
        int waited = 0;
        while (waited < 60000 &&
               !llamaSlotCv_.wait_for(
                   slotLock, std::chrono::milliseconds(250),
                   [this, llamaEpoch] {
                     return phoenix::inference::shouldAbort(llamaEpoch) ||
                            llamaChatWaiters_.load(std::memory_order_relaxed) ==
                                0;
                   })) {
          waited += 250;
        }
        if (phoenix::inference::shouldAbort(llamaEpoch)) {
          return json{{"ok", false},
                      {"error", "aborted"},
                      {"provider", "llamacpp"}};
        }
      } else {
        /* Only drain leftover /phx/cancel. Waiting for inFlight=0 here
           ate the 180s client timeout while the last tick (or another
           chat) still generated, so report→ask returned empty. Queue
           for the slot instead; snapshot after acquire. */
        int drainWaited = 0;
        while (drainWaited < 8000 &&
               phoenix::inference::pendingCancelNotifies().load(
                   std::memory_order_acquire) > 0) {
          llamaSlotCv_.wait_for(slotLock, std::chrono::milliseconds(50));
          drainWaited += 50;
        }
      }
      const int maxSlots = llamaMaxParallelSlots();
      /* v10.2: a mission tick must not park for a full minute on a busy
         slot - it re-queues next tick anyway, and a 60s stall inside the
         deliberator also blocks that mission's own progress reporting.
         Interactive chat keeps the long budget. */
      const int slotWaitCap = lowPriority ? 15000 : 180000;
      int slotWaited = 0;
      while (slotWaited < slotWaitCap &&
             !llamaSlotCv_.wait_for(
                 slotLock, std::chrono::milliseconds(250),
                 [this, maxSlots, llamaEpoch, lowPriority] {
                   if (lowPriority &&
                       phoenix::inference::shouldAbort(llamaEpoch))
                     return true;
                   return llamaSlotsInUse_.load(std::memory_order_relaxed) <
                          maxSlots;
                 })) {
        slotWaited += 250;
      }
      if (lowPriority && phoenix::inference::shouldAbort(llamaEpoch)) {
        return json{{"ok", false},
                    {"error", "aborted"},
                    {"provider", "llamacpp"}};
      }
      if (lowPriority &&
          phoenix::inference::blockLowPriorityGenerates().load(
              std::memory_order_acquire)) {
        return json{{"ok", false},
                    {"error", "mission-complete"},
                    {"provider", "llamacpp"}};
      }
      if (llamaSlotsInUse_.load(std::memory_order_relaxed) >= maxSlots) {
        return json{{"ok", false},
                    {"error", "llama-slot-busy"},
                    {"retryAfterMs", 2000},
                    {"provider", "llamacpp"}};
      }
      llamaSlotsInUse_.fetch_add(1, std::memory_order_relaxed);
      phoenix::inference::llamaSlotsHeld().fetch_add(1,
                                                     std::memory_order_acq_rel);
      if (!lowPriority)
        llamaEpoch = phoenix::inference::currentAbortEpoch();
    }
    /* Only settle after a leftover /phx/cancel. Report no longer
       aborts the last tick; sleeping 2s here used to pile onto the
       180s ask while llama was still owned by that generate. */
    if (!lowPriority &&
        phoenix::inference::pendingCancelNotifies().load(
            std::memory_order_acquire) > 0)
      std::this_thread::sleep_for(std::chrono::milliseconds(2000));
    struct ReleaseSlot {
      GatewayServer *self;
      ~ReleaseSlot() {
        phoenix::inference::llamaSlotsHeld().fetch_sub(
            1, std::memory_order_acq_rel);
        self->llamaSlotsInUse_.fetch_sub(1, std::memory_order_relaxed);
        self->llamaSlotCv_.notify_all();
      }
    } releaseSlot{this};
    bool voterEnabled = false;
    int numPasses = 5;
    double maskRate = 0.05;
    try {
      voterEnabled = phoenix::cfgOr<bool>("llama_voter.enabled", false);
    } catch (...) {}
    if (voterEnabled) {
      try { numPasses = phoenix::cfgOr<int>("llama_voter.numPasses", 5); } catch (...) {}
      try { maskRate = phoenix::cfgOr<double>("llama_voter.maskRate", 0.05); } catch (...) {}
    }
    if (!voterEnabled || numPasses <= 1 || maskRate <= 0.0) {
      return callLlamaCppBackend(text, graphContext, maxTokens, inferenceOptions);
    }

    auto maskTokens = [&](const std::string &s,
                          std::mt19937 &rng) -> std::string {
      auto toks = tokenize(s);
      if (toks.empty()) return s;
      std::vector<std::string> out;
      out.reserve(toks.size());
      std::uniform_real_distribution<double> dist(0.0, 1.0);
      for (auto &t : toks) {
        if (dist(rng) >= maskRate) out.push_back(t);
      }
      if (out.empty()) out.push_back(toks[rng() % toks.size()]);
      std::string joined;
      for (size_t i = 0; i < out.size(); ++i) {
        if (i) joined += ' ';
        joined += out[i];
      }
      return joined;
    };

    std::vector<json> candidates;
    candidates.reserve(numPasses);
    std::random_device rd;
    std::mt19937 rng(rd());
    auto reqEmb = textToMiniEmbedding(text, 64);
    json best;
    double bestScore = -1e9;
    for (int i = 0; i < numPasses; ++i) {
      std::string mtext = (i == 0) ? text : maskTokens(text, rng);
      std::string mctx = (i == 0) ? graphContext : maskTokens(graphContext, rng);
      json r = callLlamaCppBackend(mtext, mctx, maxTokens, inferenceOptions);
      if (!r.is_object()) continue;
      std::string reply = r.value("reply", "");
      if (reply.empty()) continue;
      auto repEmb = textToMiniEmbedding(reply, 64);
      double affinity = cosineSim(reqEmb, repEmb);
      double lenNorm = 1.0 / (1.0 + std::abs((double)reply.size() - (double)text.size()) / 100.0);
      double score = 0.7 * clamp01((affinity + 1.0) * 0.5) + 0.3 * lenNorm;
      if (score > bestScore) {
        bestScore = score;
        best = r;
      }
      candidates.push_back(std::move(r));
    }

    if (!best.is_object()) {
      return callLlamaCppBackend(text, graphContext, maxTokens, inferenceOptions);
    }
    best["rfVotes"] = static_cast<int>(candidates.size());
    best["rfBestScore"] = bestScore;
    best["rfMethod"] = "llama-server-random-forest-micro-mask";
    return best;
  }

  json chatWithBitNet(const std::string &text, const std::string &graphContext,
                      int maxTokens,
                      const json &inferenceOptions = json::object()) {
    return chatWithExternalAdapter(
        "bitnet", config_.bitnetBaseUrl, config_.bitnetModel,
        config_.bitnetRequestTimeoutMs, text, graphContext, maxTokens,
        inferenceOptions);
  }

