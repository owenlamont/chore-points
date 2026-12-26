import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, expect, test, vi } from "vitest";
import { App } from "./App";

afterEach(cleanup);

test("shows the API as up when the health check succeeds", async () => {
	vi.spyOn(globalThis, "fetch").mockResolvedValue(
		Response.json({ status: "ok" }),
	);

	render(<App />);

	expect(await screen.findByText("API: up")).toBeTruthy();
});

test("shows the API as down when the health check fails", async () => {
	vi.spyOn(globalThis, "fetch").mockResolvedValue(
		new Response(null, { status: 503 }),
	);

	render(<App />);

	expect(await screen.findByText("API: down")).toBeTruthy();
});

test("shows the API as down when the health check returns an unexpected body", async () => {
	vi.spyOn(globalThis, "fetch").mockResolvedValue(
		Response.json({ status: "degraded" }),
	);

	render(<App />);

	expect(await screen.findByText("API: down")).toBeTruthy();
});

test("links to the third-party licences", () => {
	vi.spyOn(globalThis, "fetch").mockResolvedValue(
		Response.json({ status: "ok" }),
	);

	render(<App />);

	expect(
		screen
			.getByRole("link", { name: "Third-party licences" })
			.getAttribute("href"),
	).toBe("/third-party-licences.txt");
});
