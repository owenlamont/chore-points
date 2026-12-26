import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, expect, test, vi } from "vitest";
import { App } from "./App";

afterEach(cleanup);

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
		name: "an expired session",
		response: new Response(null, { status: 401 }),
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
