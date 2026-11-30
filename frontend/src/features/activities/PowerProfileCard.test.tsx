import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ToastProvider } from "../../components/ui";
import { PowerProfileCard } from "./PowerProfileCard";
import type { PowerProfile } from "./types";

const profile: PowerProfile = {
  days: 90,
  critical_power: { cp_w: 300, w_prime_j: 20000, r_squared: 0.995, points: 5 },
  ftp_current_w: 270,
  ftp_suggestion: { ftp_w: 285.4, source_duration_s: 1200, source_activity_id: "act1", source_power_w: 300.4 },
};

function json(body: unknown, status = 200) {
  return new Response(JSON.stringify(body), { status });
}

function renderCard() {
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { mutations: { retry: false }, queries: { retry: false } } })}>
      <ToastProvider>
        <PowerProfileCard athleteId="a1" />
      </ToastProvider>
    </QueryClientProvider>,
  );
}

describe("PowerProfileCard", () => {
  const fetchMock = vi.fn();
  let current: PowerProfile;

  beforeEach(() => {
    localStorage.clear();
    current = profile;
    fetchMock.mockImplementation((url: string, init?: RequestInit) => {
      if (url.includes("/power-profile")) return Promise.resolve(json(current));
      if (url.includes("/metrics/current")) return Promise.resolve(json({ weight_kg: { value: 75, effective_date: "2026-01-01" } }));
      if (url.endsWith("/metrics") && init?.method === "POST") return Promise.resolve(json({ id: "m1" }, 201));
      return Promise.resolve(json({}));
    });
    vi.stubGlobal("fetch", fetchMock);
  });

  afterEach(() => {
    vi.unstubAllGlobals();
    fetchMock.mockReset();
  });

  it("shows critical power with its per-kilo figure and W′", async () => {
    renderCard();
    expect(await screen.findByText("300")).toBeInTheDocument();
    expect(screen.getByText("20")).toBeInTheDocument();
    expect(screen.getByText("4.00 W/kg")).toBeInTheDocument();
  });

  it("offers the suggested FTP and saves it as today's value", async () => {
    renderCard();
    await userEvent.click(await screen.findByRole("button", { name: /285/ }));
    await waitFor(() => {
      const post = fetchMock.mock.calls.find(([url, init]) => String(url).endsWith("/metrics") && init?.method === "POST");
      expect(post).toBeDefined();
      expect(JSON.parse(post![1].body)).toMatchObject({ ftp_w: 285 });
    });
  });

  it("offers the LTHR a 20-minute test gives and saves it as today's value", async () => {
    current = {
      ...profile,
      ftp_suggestion: null,
      lthr_current: null,
      lthr_suggestion: { lthr: 171, source_plan_id: "p1", source_activity_id: "act1", source_date: "2026-11-20" },
    };
    renderCard();
    await userEvent.click(await screen.findByRole("button", { name: /171/ }));
    await waitFor(() => {
      const post = fetchMock.mock.calls.find(([url, init]) => String(url).endsWith("/metrics") && init?.method === "POST");
      expect(post).toBeDefined();
      expect(JSON.parse(post![1].body)).toMatchObject({ lthr: 171 });
    });
  });

  it("stops asking once dismissed", async () => {
    renderCard();
    await userEvent.click(await screen.findByRole("button", { name: /not now|pas maintenant/i }));
    await waitFor(() => expect(screen.queryByRole("button", { name: /285/ })).not.toBeInTheDocument());
    expect(localStorage.getItem("ftp-suggestion-dismissed:a1")).toBe("285");
  });

  it("offers an indoor FTP from indoor rides and saves it as the indoor value", async () => {
    current = {
      ...profile,
      ftp_suggestion: null,
      indoor_ftp_suggestion: { ftp_w: 250.2, source_duration_s: 1200, source_activity_id: "act2", source_power_w: 263.4 },
    };
    renderCard();
    await userEvent.click(await screen.findByRole("button", { name: /250/ }));
    await waitFor(() => {
      const post = fetchMock.mock.calls.find(([url, init]) => String(url).endsWith("/metrics") && init?.method === "POST");
      expect(post).toBeDefined();
      expect(JSON.parse(post![1].body)).toEqual({ effective_date: expect.any(String), indoor_ftp_w: 250 });
    });
  });

  it("explains a suggestion that comes from the best hour", async () => {
    current = {
      ...profile,
      ftp_suggestion: { ftp_w: 292, basis: "best_60min", source_duration_s: 3600, source_activity_id: "act1", source_power_w: 292 },
    };
    renderCard();
    expect(await screen.findByText(/(Your best hour|Votre meilleure heure), 292 W/)).toBeInTheDocument();
  });

  it("explains a suggestion that comes from a planned test", async () => {
    current = {
      ...profile,
      ftp_suggestion: {
        ftp_w: 300,
        basis: "ramp_test",
        source_duration_s: 60,
        source_activity_id: "act1",
        source_power_w: 400,
        source_plan_id: "p1",
        source_date: "2026-11-20",
      },
    };
    renderCard();
    expect(await screen.findByText(/(ramp test|test en rampe).*75 %.*400 W/)).toBeInTheDocument();
  });

  it("explains a suggestion that comes from critical power", async () => {
    current = {
      ...profile,
      ftp_suggestion: {
        ftp_w: 288,
        basis: "critical_power",
        source_duration_s: null,
        source_activity_id: null,
        source_power_w: null,
        cp_w: 300,
        cp_r_squared: 0.995,
        cp_points: 5,
      },
    };
    renderCard();
    expect(await screen.findByText(/96 % (of your critical power|de votre puissance critique), 300 W/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /288/ })).toBeInTheDocument();
  });

  it("says there is not enough data when no line can be fitted", async () => {
    current = { ...profile, critical_power: null, ftp_suggestion: null };
    renderCard();
    expect(await screen.findByText(/Not enough data|Pas encore assez/)).toBeInTheDocument();
  });
});
