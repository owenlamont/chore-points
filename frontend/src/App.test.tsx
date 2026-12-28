import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import { App } from "./App";

type GoogleOptions = {
	callback: (response: { credential: string }) => void;
};

const initialize = vi.fn<(options: GoogleOptions) => void>();
const renderButton = vi.fn();

beforeEach(() => {
	sessionStorage.clear();
	vi.stubGlobal("google", { accounts: { id: { initialize, renderButton } } });
	vi.spyOn(document.head, "append").mockImplementation((script) => {
		queueMicrotask(() => fireEvent.load(script as HTMLScriptElement));
	});
});

afterEach(() => {
	cleanup();
	vi.unstubAllGlobals();
});

test("opens the chore chart for an admin", async () => {
	vi.spyOn(globalThis, "fetch").mockImplementation(async (path) =>
		path === "/api/me"
			? Response.json({ id: 1, displayName: "Pat", role: "admin" })
			: new Response(null, { status: 503 }),
	);

	render(<App />);

	expect(await screen.findByRole("alert")).toBeTruthy();
});

test("an expired token during an admin's change asks for a new sign-in", async () => {
	sessionStorage.setItem("googleIdToken", "google-token");
	const answers: Record<string, unknown> = {
		"/api/me": { id: 1, displayName: "Pat", role: "admin" },
		"/api/admin/members": [],
		"/api/admin/chores": [],
		"/api/admin/settings": { centsPerPoint: 10 },
		"/api/admin/cash-outs": [],
	};
	const fetchMock = vi
		.spyOn(globalThis, "fetch")
		.mockImplementation(async (path, init) =>
			init?.method === "PUT"
				? new Response(null, { status: 401 })
				: Response.json(answers[String(path)]),
		);
	render(<App />);

	fireEvent.click(await screen.findByRole("button", { name: /rate/i }));

	expect(await screen.findByText(/Sign in to see/)).toBeTruthy();
	await vi.waitFor(() => expect(renderButton).toHaveBeenCalled());
	expect(sessionStorage.getItem("googleIdToken")).toBeNull();
	for (const [, init] of fetchMock.mock.calls) {
		expect(new Headers(init?.headers).get("Authorization")).toBe(
			"Bearer google-token",
		);
	}
});

test.each([
	{
		name: "a known user by name",
		response: Response.json({ id: 1, displayName: "Sam", role: "member" }),
		message: "Signed in as Sam",
	},
	{
		name: "an account outside the household",
		response: new Response(null, { status: 403 }),
		message: /isn't set up here/,
	},
	{
		name: "a visitor without a valid token",
		response: new Response(null, { status: 401 }),
		message: /Sign in to see/,
	},
	{
		name: "a failing API",
		response: new Response(null, { status: 500 }),
		message: /Reload the page/,
	},
	{
		name: "an unexpected body",
		response: Response.json({ id: 1, displayName: "Sam", role: "owner" }),
		message: /Reload the page/,
	},
])("greets $name", async ({ response, message }) => {
	vi.spyOn(globalThis, "fetch").mockResolvedValue(response);

	render(<App />);

	expect(await screen.findByText(message)).toBeTruthy();
});

test("signing in sends Google's token, and signing out forgets it", async () => {
	const sentTokens: (string | null)[] = [];
	vi.spyOn(globalThis, "fetch").mockImplementation(async (_url, init) => {
		const token = new Headers(init?.headers).get("Authorization");
		sentTokens.push(token);
		return token === "Bearer google-token"
			? Response.json({ id: 1, displayName: "Sam", role: "member" })
			: new Response(null, { status: 401 });
	});
	render(<App />);
	await vi.waitFor(() => expect(renderButton).toHaveBeenCalled());

	initialize.mock.lastCall?.[0].callback({ credential: "google-token" });
	fireEvent.click(await screen.findByRole("button", { name: "Sign out" }));

	expect(await screen.findByText(/Sign in to see/)).toBeTruthy();
	expect(sentTokens.at(-1)).not.toContain("google-token");
});

test("keeps an agent's request while asking for a sign-in", async () => {
	window.history.replaceState(null, "", "/connect?client_id=abc");
	vi.spyOn(globalThis, "fetch").mockResolvedValue(
		new Response(null, { status: 401 }),
	);
	render(<App />);

	expect(await screen.findByText(/Sign in as an admin/)).toBeTruthy();
	expect(window.location.search).toBe("?client_id=abc");
	window.history.replaceState(null, "", "/");
});

test.each([
	{ name: "Privacy", href: "/privacy" },
	{ name: "Third-party licences", href: "/third-party-licences.txt" },
])("links to $name", ({ name, href }) => {
	vi.spyOn(globalThis, "fetch").mockResolvedValue(
		Response.json({ id: 1, displayName: "Sam", role: "member" }),
	);

	render(<App />);

	expect(screen.getByRole("link", { name }).getAttribute("href")).toBe(href);
});
