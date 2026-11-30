import { render, screen } from '@testing-library/react';
import App from './App';
import { api } from './api/client';

/* CRA sets `resetMocks: true`, so implementations must be (re)installed in
   beforeEach - a mockResolvedValue inside the factory is cleared by then. */
jest.mock('./api/client', () => ({
  api: {
    authMe: jest.fn(),
    authLogout: jest.fn(),
    pollGet: jest.fn(),
    statusPanel: jest.fn(),
    systemStatus: jest.fn(),
    contextHint: jest.fn(),
    missionAssign: jest.fn(),
    missionReport: jest.fn(),
    autonomyInterject: jest.fn(),
    autonomyLoop: jest.fn(),
    estop: jest.fn(),
    missionFile: jest.fn()
  }
}));

jest.mock('./components/AuthGate', () => ({
  __esModule: true,
  default: ({ children }) => children
}));

jest.mock('./components/OpsPanel', () => ({
  __esModule: true,
  default: () => <div>ops-panel-mock</div>
}));

jest.mock('./components/WorldPanel', () => ({
  __esModule: true,
  default: () => <div>world-panel-mock</div>
}));

jest.mock('./components/ConfigPanel', () => ({
  __esModule: true,
  default: () => <div>config-panel-mock</div>
}));

beforeEach(() => {
  localStorage.clear();
  api.authMe.mockResolvedValue({ ok: true, user: { username: 'admin', role: 'admin', email: 'a@b.c' } });
  api.authLogout.mockResolvedValue({ ok: true });
  api.pollGet.mockResolvedValue({ body: { ok: true }, bytes: 11 });
  api.statusPanel.mockResolvedValue({ ok: true });
  api.systemStatus.mockResolvedValue({ ok: true, uptime: 1 });
  api.contextHint.mockResolvedValue({ ok: true, contextHint: '' });
  api.missionFile.mockResolvedValue({ ok: true, files: [], content: '' });
});

test('renders the shell with the first screen, nav and language defaults', async () => {
  render(<App />);
  expect(screen.getByText(/079 phoenix/i)).toBeInTheDocument();
  expect(screen.getByText('新会话')).toBeInTheDocument();
  expect(screen.getByText('退出登录')).toBeInTheDocument();
  expect(screen.getAllByText(/World/).length).toBeGreaterThan(0);
  expect(screen.getAllByText(/运维/).length).toBeGreaterThan(0);
  // First screen: the "what is the system doing now" card and the empty state.
  expect(screen.getAllByText('系统正在做什么').length).toBeGreaterThan(0);
  expect(screen.getByText('开始一段对话')).toBeInTheDocument();
});
