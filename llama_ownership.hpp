/* llama_ownership.hpp - deterministic llama-server (Granite :8100) ownership.

   Production had a production-path llama-server process alive but not
   listening, while an old mergebuild llama-server already held :8100.  The old
   gateway code blindly created a new process (and opened the log/pid files)
   whenever autoStart was on; the newcomer then failed to bind and stayed
   around as a duplicate non-listening process, or the launch path was
   skipped entirely because the exe/model paths were resolved against
   cwd=system32.

   The policy here is intentionally small and testable:
     - a port that is already listening is adopted, never duplicated;
     - a pid recorded in the gateway's pid file that is alive but is NOT the
       listener is a stale duplicate owned by this gateway and is terminated;
     - a new process is spawned only when nothing listens on the port.
   The actual process/port probes are thin OS wrappers; decide() is pure. */
#pragma once

#include <cstdint>
#include <filesystem>
#include <fstream>
#include <string>
#include <vector>

#ifdef _WIN32
#ifndef WIN32_LEAN_AND_MEAN
#define WIN32_LEAN_AND_MEAN
#endif
#include <winsock2.h>
#include <ws2tcpip.h>
#include <windows.h>
#include <iphlpapi.h>
#else
#include <arpa/inet.h>
#include <netinet/in.h>
#include <signal.h>
#include <sys/socket.h>
#include <unistd.h>
#endif

namespace phoenix {
namespace llama_ownership {

struct Inputs {
  bool portListening{false};
  bool listenerPidKnown{false};
  long long listenerPid{0};
  bool ownedPidPresent{false};
  bool ownedPidAlive{false};
  long long ownedPid{0};
};

enum class Action {
  Spawn,
  AdoptListener,
  TerminateOwnedThenSpawn,
  TerminateOwnedThenAdopt,
};

struct Decision {
  Action action{Action::Spawn};
  bool terminateOwned{false};
  bool spawn{true};
  const char *reason{"spawn"};
};

inline Decision decide(const Inputs &in) {
  Decision d;
  if (in.portListening) {
    /* An existing listener always wins: never spawn a second process that
       would fail to bind and linger as a non-listening ghost. */
    d.spawn = false;
    const bool ownedIsListener =
        in.ownedPidAlive && in.ownedPid > 0 && in.listenerPidKnown &&
        in.listenerPid == in.ownedPid;
    const bool ownedIsStaleDuplicate =
        in.ownedPidAlive && in.ownedPid > 0 && in.listenerPidKnown &&
        in.listenerPid > 0 && in.listenerPid != in.ownedPid;
    if (ownedIsStaleDuplicate) {
      d.action = Action::TerminateOwnedThenAdopt;
      d.terminateOwned = true;
      d.spawn = false;
      d.reason = "port already served; terminating stale owned duplicate";
    } else if (ownedIsListener) {
      d.action = Action::AdoptListener;
      d.reason = "owned llama-server already listening";
    } else {
      d.action = Action::AdoptListener;
      d.reason = "port already served; adopting existing listener";
    }
    return d;
  }
  if (in.ownedPidAlive && in.ownedPid > 0) {
    d.action = Action::TerminateOwnedThenSpawn;
    d.terminateOwned = true;
    d.spawn = true;
    d.reason = "owned process alive but not listening; restarting it";
    return d;
  }
  d.action = Action::Spawn;
  d.spawn = true;
  d.reason = "no listener; spawning granite";
  return d;
}

inline long long readPidFile(const std::string &path) {
  std::ifstream in(path);
  if (!in) return 0;
  long long pid = 0;
  in >> pid;
  return pid > 0 ? pid : 0;
}

inline bool processAlive(long long pid) {
  if (pid <= 0) return false;
#ifdef _WIN32
  HANDLE h = OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, FALSE,
                         static_cast<DWORD>(pid));
  if (!h) return false;
  DWORD code = 0;
  const bool alive = GetExitCodeProcess(h, &code) && code == STILL_ACTIVE;
  CloseHandle(h);
  return alive;
#else
  return ::kill(static_cast<pid_t>(pid), 0) == 0;
#endif
}

inline bool terminateProcess(long long pid) {
  if (pid <= 0) return false;
#ifdef _WIN32
  HANDLE h = OpenProcess(PROCESS_TERMINATE | SYNCHRONIZE, FALSE,
                         static_cast<DWORD>(pid));
  if (!h) return false;
  const bool ok = TerminateProcess(h, 1) != 0;
  WaitForSingleObject(h, 2000);
  CloseHandle(h);
  return ok;
#else
  if (::kill(static_cast<pid_t>(pid), SIGTERM) != 0) return false;
  return true;
#endif
}

inline long long tcpListenerPid(int port) {
#ifdef _WIN32
  if (port <= 0) return 0;
  DWORD size = 0;
  DWORD rc = GetExtendedTcpTable(nullptr, &size, FALSE, AF_INET,
                                 TCP_TABLE_OWNER_PID_LISTENER, 0);
  if (rc != ERROR_INSUFFICIENT_BUFFER || size == 0) return 0;
  std::vector<unsigned char> buf(size);
  rc = GetExtendedTcpTable(buf.data(), &size, FALSE, AF_INET,
                           TCP_TABLE_OWNER_PID_LISTENER, 0);
  if (rc != NO_ERROR) return 0;
  auto *table = reinterpret_cast<MIB_TCPTABLE_OWNER_PID *>(buf.data());
  for (DWORD i = 0; i < table->dwNumEntries; ++i) {
    const auto &row = table->table[i];
    const int localPort = static_cast<int>(ntohs(static_cast<u_short>(row.dwLocalPort)));
    if (localPort == port) return static_cast<long long>(row.dwOwningPid);
  }
  return 0;
#else
  (void)port;
  return 0;
#endif
}

inline bool tcpPortListening(int port) {
  if (port <= 0) return false;
#ifdef _WIN32
  /* Authoritative LISTEN table first: a connect() probe is intrusive and can
     false-negative when a real listener's accept backlog is already full. */
  if (tcpListenerPid(port) > 0) return true;
  static const bool wsaReady = [] {
    WSADATA data{};
    return WSAStartup(MAKEWORD(2, 2), &data) == 0;
  }();
  if (!wsaReady) return false;
  SOCKET s = socket(AF_INET, SOCK_STREAM, IPPROTO_TCP);
  if (s == INVALID_SOCKET) return false;
  sockaddr_in addr{};
  addr.sin_family = AF_INET;
  addr.sin_port = htons(static_cast<unsigned short>(port));
  inet_pton(AF_INET, "127.0.0.1", &addr.sin_addr);
  const bool busy =
      connect(s, reinterpret_cast<sockaddr *>(&addr), sizeof(addr)) == 0;
  closesocket(s);
  return busy;
#else
  int s = ::socket(AF_INET, SOCK_STREAM, IPPROTO_TCP);
  if (s < 0) return false;
  sockaddr_in addr{};
  addr.sin_family = AF_INET;
  addr.sin_port = htons(static_cast<unsigned short>(port));
  inet_pton(AF_INET, "127.0.0.1", &addr.sin_addr);
  const bool busy =
      ::connect(s, reinterpret_cast<sockaddr *>(&addr), sizeof(addr)) == 0;
  ::close(s);
  return busy;
#endif
}

}  // namespace llama_ownership
}  // namespace phoenix
