// Isolated fake gateway for the ops-hardening rehearsal ONLY.
// Never installed, never started against production ports.  It mimics the
// three boot behaviours the watchdog must distinguish:
//   healthy  - LISTEN + instant JSON 200
//   slowflag - healthy, but requests that START while a flag file exists are
//              delayed 3 s (a single slow probe; must not restart anything)
//   stall    - LISTEN + accept + never respond (port up, request slow)
//   noport   - alive, no listener (boot that never binds)
// Port comes from CONTROLLER_PORT (the wrapper's rotated port), exactly like
// the real gateway reads it.
#include <winsock2.h>
#include <windows.h>
#include <ws2tcpip.h>

#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <mutex>
#include <string>
#include <thread>

static int g_port = 5396;
static std::string g_mode = "healthy";
static std::string g_flag;

static void logline(const char* msg) {
  SYSTEMTIME st;
  GetLocalTime(&st);
  std::printf("[fake-gateway] %04d-%02d-%02d %02d:%02d:%02d pid=%lu mode=%s port=%d %s\n",
              st.wYear, st.wMonth, st.wDay, st.wHour, st.wMinute, st.wSecond,
              (unsigned long)GetCurrentProcessId(), g_mode.c_str(), g_port, msg);
  std::fflush(stdout);
}

static bool file_exists(const std::string& p) {
  if (p.empty()) return false;
  return GetFileAttributesA(p.c_str()) != INVALID_FILE_ATTRIBUTES;
}

static void respond(SOCKET s) {
  const char* body = "{\"ok\":true,\"result\":{\"missions\":[],\"fake\":true}}";
  char hdr[512];
  int n = std::snprintf(hdr, sizeof(hdr),
                        "HTTP/1.1 200 OK\r\nContent-Type: application/json\r\n"
                        "Content-Length: %d\r\nConnection: close\r\n\r\n",
                        (int)std::strlen(body));
  send(s, hdr, n, 0);
  send(s, body, (int)std::strlen(body), 0);
}

static void handle_client(SOCKET c) {
  char buf[2048];
  int got = recv(c, buf, sizeof(buf) - 1, 0);
  if (got <= 0) {
    closesocket(c);
    return;
  }
  buf[got] = 0;
  if (g_mode == "slowflag" && file_exists(g_flag)) {
    // Consume-once: the first request that sees the flag is delayed 3 s and
    // the flag is deleted, so exactly ONE probe is slow (2026-11-21 rule:
    // a single slow probe must not restart anything).  Concurrent followers
    // are answered immediately.
    static std::mutex slowMu;
    bool consume = false;
    {
      std::lock_guard<std::mutex> lk(slowMu);
      if (file_exists(g_flag)) {
        DeleteFileA(g_flag.c_str());
        consume = true;
      }
    }
    if (consume) {
      logline("slow request (flag consumed) -> delay 3000ms");
      Sleep(3000);
    }
  }
  respond(c);
  shutdown(c, SD_SEND);
  closesocket(c);
}

int main(int argc, char** argv) {
  if (argc > 1) g_mode = argv[1];
  if (argc > 2) g_flag = argv[2];
  if (const char* p = std::getenv("CONTROLLER_PORT")) g_port = std::atoi(p);
  WSADATA wsa;
  if (WSAStartup(MAKEWORD(2, 2), &wsa) != 0) {
    std::fprintf(stderr, "WSAStartup failed\n");
    return 2;
  }
  if (g_mode == "noport") {
    logline("no-listener mode: process alive, nothing bound");
    while (true) Sleep(1000);
  }
  SOCKET ls = socket(AF_INET, SOCK_STREAM, IPPROTO_TCP);
  if (ls == INVALID_SOCKET) {
    std::fprintf(stderr, "socket failed\n");
    return 2;
  }
  int yes = 1;
  setsockopt(ls, SOL_SOCKET, SO_REUSEADDR, (const char*)&yes, sizeof(yes));
  sockaddr_in a{};
  a.sin_family = AF_INET;
  a.sin_addr.s_addr = htonl(INADDR_LOOPBACK);
  a.sin_port = htons((u_short)g_port);
  if (bind(ls, (sockaddr*)&a, sizeof(a)) != 0) {
    std::fprintf(stderr, "bind failed port=%d err=%d\n", g_port, WSAGetLastError());
    return 3;
  }
  if (listen(ls, 128) != 0) {
    std::fprintf(stderr, "listen failed\n");
    return 3;
  }
  if (g_mode == "stall") {
    logline("stall mode: accepting and holding connections without responding");
  } else {
    logline("listening");
  }
  while (true) {
    SOCKET c = accept(ls, nullptr, nullptr);
    if (c == INVALID_SOCKET) {
      Sleep(50);
      continue;
    }
    if (g_mode == "stall") {
      std::thread([c]() {
        Sleep(3600000);
        closesocket(c);
      }).detach();
    } else {
      std::thread(handle_client, c).detach();
    }
  }
  return 0;
}
