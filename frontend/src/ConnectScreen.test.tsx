import {
	act,
	cleanup,
	fireEvent,
	render,
	screen,
} from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import { App } from "./App";

const query = "?client_id=abc&redirect_uri=http%3A%2F%2Flocalhost%3A4000%2Fcb";
const details = {
	clientName: "Codex",
	redirectUri: "http://localhost:4000/cb",
	cancelUrl: "http://localhost:4000/cb?error=access_denied",
};
let role: "admin" | "member";
let preview: () => Response | Promise<Response>;
let approval: () => Response;
let bodies: unknown[];

beforeEach(() => {
	role = "admin";
	preview = () => Response.json(details);
	approval = () =>
		Response.json({ redirectUrl: "http://localhost:4000/cb?code=example" });
	bodies = [];
	window.history.replaceState(null, "", `/connect${query}`);
	vi.spyOn(window.location, "assign").mockImplementation(() => {});
	vi.spyOn(globalThis, "fetch").mockImplementation(async (path, init) => {
		if (path === "/api/me") {
			return Response.json({ id: 1, displayName: "Pat", role });
		}
		bodies.push(JSON.parse(String(init?.body)));
		return path === "/api/admin/agents/preview" ? preview() : approval();
	});
});

afterEach(() => {
	cleanup();
	window.history.replaceState(null, "", "/");
});

test("shows who is asking and where the browser goes, then allows it", async () => {
	render(<App />);

	expect(await screen.findByText("Codex (not verified)")).toBeTruthy();
	expect(
		screen.getByText("localhost:4000, an app on this computer"),
	).toBeTruthy();
	expect(window.location.assign).not.toHaveBeenCalled();
	fireEvent.click(screen.getByRole("button", { name: "Allow" }));

	expect(await screen.findByText(/You can close this tab/)).toBeTruthy();
	expect(window.location.assign).toHaveBeenCalledExactlyOnceWith(
		"http://localhost:4000/cb?code=example",
	);
	const sent = { client_id: "abc", redirect_uri: "http://localhost:4000/cb" };
	expect(bodies).toEqual([sent, sent]);
});

test("names a remote destination without calling it local", async () => {
	preview = () =>
		Response.json({
			...details,
			redirectUri: "https://claude.ai/api/mcp/auth_callback",
		});
	render(<App />);

	expect(await screen.findByText("claude.ai")).toBeTruthy();
});

test("cancels without approving", async () => {
	render(<App />);
	fireEvent.click(await screen.findByRole("button", { name: "Cancel" }));

	expect(window.location.assign).toHaveBeenCalledExactlyOnceWith(
		details.cancelUrl,
	);
	expect(bodies).toHaveLength(1);
});

test("offers another try when approval fails", async () => {
	approval = () => new Response(null, { status: 503 });
	render(<App />);
	const allow = await screen.findByRole<HTMLButtonElement>("button", {
		name: "Allow",
	});
	fireEvent.click(allow);

	expect(await screen.findByText(/Couldn't connect the agent/)).toBeTruthy();
	expect(allow.disabled).toBe(false);
	expect(window.location.assign).not.toHaveBeenCalled();
});

test("never leaves the page for a refused request", async () => {
	preview = () => new Response(null, { status: 400 });
	render(<App />);

	expect(await screen.findByText(/sign-in link isn't valid/)).toBeTruthy();
	expect(screen.queryByRole("button", { name: "Allow" })).toBeNull();
	expect(window.location.assign).not.toHaveBeenCalled();
});

test("refuses a member", async () => {
	role = "member";
	render(<App />);

	expect(
		await screen.findByText("Only an admin can connect an agent."),
	).toBeTruthy();
	expect(bodies).toEqual([]);
});

test.each([200, 400])(
	"ignores a preview answered with HTTP %s after leaving",
	async (status) => {
		const pending = Promise.withResolvers<Response>();
		preview = () => pending.promise;
		const { unmount } = render(<App />);
		await screen.findByText("Checking the request…");
		unmount();
		await act(async () => {
			pending.resolve(Response.json(details, { status }));
			await pending.promise;
		});
		expect(screen.queryByText(/sign-in link isn't valid/)).toBeNull();
	},
);
