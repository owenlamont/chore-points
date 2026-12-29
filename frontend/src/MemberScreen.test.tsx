import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import type { Balance, MemberChore } from "./api";
import { MemberScreen } from "./MemberScreen";

const bins: MemberChore = {
	id: 1,
	templateId: null,
	title: "Take the bins out",
	points: 5,
	settled: false,
	canSubmit: true,
	coAssigneeNames: [],
	creditedPoints: null,
	dueOn: "2026-03-02",
	status: "open",
};
const balance: Balance = {
	earnedPoints: 80,
	redeemablePoints: 50,
	requestedPoints: 0,
	centsPerPoint: 10,
};

let answers: Record<string, () => Response>;
let writes: { route: string; body: unknown }[];

beforeEach(() => {
	writes = [];
	answers = {
		"GET /api/chores": () => Response.json([bins]),
		"GET /api/balance": () => Response.json(balance),
		"GET /api/cash-outs": () => Response.json([]),
	};
	vi.spyOn(globalThis, "fetch").mockImplementation(async (path, init) => {
		const route = `${init?.method ?? "GET"} ${path}`;
		if (init?.body) {
			writes.push({ route, body: JSON.parse(String(init.body)) });
		}
		return answers[route]?.() ?? new Response(null, { status: 409 });
	});
});
afterEach(cleanup);

test("hands in a chore and leaves the others to do", async () => {
	answers["GET /api/chores"] = () =>
		Response.json([bins, { ...bins, id: 2, title: "Mow" }]);
	answers["POST /api/chores/1/submit"] = () =>
		Response.json({ ...bins, status: "submitted", canSubmit: false });
	render(<MemberScreen />);

	fireEvent.click(
		await screen.findByRole("button", { name: /Hand in “Take the bins/ }),
	);

	expect(
		await screen.findByText("Handed in “Take the bins out”."),
	).toBeTruthy();
	expect(screen.getByText(/Waiting for approval/)).toBeTruthy();
	expect(screen.getAllByRole("button", { name: /Hand in/ })).toHaveLength(1);
});

test("orders to-do chores by due date and then by title", async () => {
	answers["GET /api/chores"] = () =>
		Response.json([
			{ ...bins, title: "Exercise 10" },
			{ ...bins, id: 2, title: "Exercise 2" },
			{ ...bins, id: 3, title: "Check answers", dueOn: "2026-03-03" },
		]);
	render(<MemberScreen />);

	const buttons = await screen.findAllByRole("button", { name: /^Hand in “/ });
	expect(buttons.map((button) => button.getAttribute("aria-label"))).toEqual([
		expect.stringContaining("Exercise 2"),
		expect.stringContaining("Exercise 10"),
		expect.stringContaining("Check answers"),
	]);
});

test("offers a rejected chore again and says so when that fails", async () => {
	answers["GET /api/chores"] = () =>
		Response.json([{ ...bins, status: "rejected" }]);
	render(<MemberScreen />);

	fireEvent.click(await screen.findByText("Hand in again"));

	expect(await screen.findByText(/Couldn't hand in/)).toBeTruthy();
	expect(screen.getByText(/Not approved/)).toBeTruthy();
});

test("leaves expired chores out", async () => {
	answers["GET /api/chores"] = () =>
		Response.json([{ ...bins, status: "expired", canSubmit: false }]);
	render(<MemberScreen />);

	expect(await screen.findByText(/Nothing left to hand in/)).toBeTruthy();
	expect(screen.queryByText("Take the bins out")).toBeNull();
});

test("shows redeemable points in money apart from the total earned", async () => {
	render(<MemberScreen />);

	expect((await screen.findByText("50")).parentElement?.textContent).toBe(
		"50 to cash in, worth $5.00",
	);
	expect(screen.getByText("80 earned in total")).toBeTruthy();
});

test("asks for part of the balance and holds those points back", async () => {
	answers["POST /api/cash-outs"] = () =>
		Response.json(
			{ id: 1, points: 30, centsPerPoint: 10, paid: false },
			{ status: 201 },
		);
	render(<MemberScreen />);
	const points = await screen.findByLabelText("Points to cash in");
	expect(points).toHaveProperty("value", "50");

	fireEvent.change(points, { target: { value: "30" } });
	expect(screen.getByText("Worth $3.00.")).toBeTruthy();
	fireEvent.click(screen.getByRole("button", { name: "Ask for the money" }));

	expect(await screen.findByText("Asked for $3.00.")).toBeTruthy();
	expect(writes).toEqual([
		{ route: "POST /api/cash-outs", body: { points: 30 } },
	]);
	expect(screen.getByText("30 waiting to be paid")).toBeTruthy();
	expect(screen.getByText("80 earned in total")).toBeTruthy();
	expect(screen.getByText(/30 points for \$3\.00, not paid yet/)).toBeTruthy();
	expect(points).toHaveProperty("value", "20");
});

test("keeps the balance when a cash-out is refused", async () => {
	render(<MemberScreen />);

	fireEvent.click(
		await screen.findByRole("button", { name: "Ask for the money" }),
	);

	expect(await screen.findByText(/Couldn't ask for that/)).toBeTruthy();
	expect(screen.queryByText(/waiting to be paid/)).toBeNull();
});

test("shows an empty account without a cash-out form", async () => {
	answers["GET /api/chores"] = () => Response.json([]);
	answers["GET /api/balance"] = () =>
		Response.json({ ...balance, redeemablePoints: 0 });
	answers["GET /api/cash-outs"] = () =>
		Response.json([{ id: 1, points: 5, centsPerPoint: 2, paid: true }]);
	render(<MemberScreen />);

	expect(await screen.findByText(/Nothing left to hand in/)).toBeTruthy();
	expect(screen.getByText(/No points to cash in/)).toBeTruthy();
	expect(screen.getByText(/5 points for \$0\.10, paid/)).toBeTruthy();
});

test("says so when the account can't be loaded", async () => {
	answers = {};
	render(<MemberScreen />);

	expect(await screen.findByRole("alert")).toBeTruthy();
});

test("shows pending points, a paid share and a closed unclaimed chore", async () => {
	answers["GET /api/chores"] = () =>
		Response.json([
			{
				...bins,
				status: "approved",
				canSubmit: false,
				coAssigneeNames: ["Alex"],
			},
			{
				...bins,
				id: 2,
				title: "Sweep",
				status: "approved",
				canSubmit: false,
				settled: true,
				creditedPoints: 3,
			},
			{
				...bins,
				id: 3,
				title: "Water the plants",
				canSubmit: false,
				settled: true,
			},
		]);
	render(<MemberScreen />);

	expect(await screen.findByText(/Approved · points pending/)).toBeTruthy();
	expect(screen.getByText("With Alex")).toBeTruthy();
	expect(screen.getByText(/Approved · 3 points/)).toBeTruthy();
	expect(screen.getByText(/Closed · not handed in/)).toBeTruthy();
	expect(screen.queryByRole("button", { name: /Hand in/ })).toBeNull();
});
