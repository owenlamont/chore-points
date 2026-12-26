import {
	cleanup,
	fireEvent,
	render,
	screen,
	waitFor,
} from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import { AdminScreen } from "./AdminScreen";
import type { Chore } from "./api";

const members = [
	{ id: 2, displayName: "Sam" },
	{ id: 3, displayName: "Alex" },
];
const bins: Chore = {
	id: 1,
	templateId: null,
	title: "Take the bins out",
	points: 5,
	assigneeId: 2,
	dueOn: "2026-03-02",
	status: "open",
};

let answers: Record<string, () => Response>;
let writes: { route: string; body: unknown }[];

beforeEach(() => {
	writes = [];
	answers = {
		"GET /api/admin/members": () => Response.json(members),
		"GET /api/admin/chores": () =>
			Response.json([
				bins,
				{ ...bins, id: 2, title: "Sweep", status: "submitted", templateId: 1 },
			]),
		"GET /api/admin/settings": () => Response.json({ centsPerPoint: 10 }),
		"GET /api/admin/cash-outs": () => Response.json([]),
	};
	vi.spyOn(globalThis, "fetch").mockImplementation(async (path, init) => {
		const route = `${init?.method ?? "GET"} ${path}`;
		if (init?.body) {
			writes.push({ route, body: JSON.parse(String(init.body)) });
		}
		return answers[route]?.() ?? new Response(null, { status: 404 });
	});
});
afterEach(cleanup);

test("offers a new assignee only for open chores", async () => {
	render(<AdminScreen />);

	expect(await screen.findByLabelText(/Who does “Take the bins/)).toBeTruthy();
	expect(screen.queryByLabelText(/Who does “Sweep/)).toBeNull();
	expect(screen.getByText("Waiting for approval, repeats")).toBeTruthy();
});

test("moves a chore to the chosen member", async () => {
	answers["PATCH /api/admin/chores/1"] = () =>
		Response.json({ ...bins, assigneeId: 3 });
	render(<AdminScreen />);

	fireEvent.change(await screen.findByLabelText(/Who does “Take the bins/), {
		target: { value: "3" },
	});

	expect(await screen.findByText(/Moved .* to Alex/)).toBeTruthy();
	expect(writes).toEqual([
		{ route: "PATCH /api/admin/chores/1", body: { assigneeId: 3 } },
	]);
});

test("keeps the assignee when a move is refused", async () => {
	answers["PATCH /api/admin/chores/1"] = () =>
		new Response(null, { status: 409 });
	render(<AdminScreen />);
	const picker = await screen.findByLabelText(/Who does “Take the bins/);

	fireEvent.change(picker, { target: { value: "3" } });

	expect(await screen.findByText(/Couldn't move/)).toBeTruthy();
	expect(picker).toHaveProperty("value", "2");
});

test("creates a weekly chore that members take in turns", async () => {
	answers["POST /api/admin/chores"] = () =>
		Response.json({ ...bins, id: 3, title: "Mow" }, { status: 201 });
	render(<AdminScreen />);

	fireEvent.change(await screen.findByLabelText("What needs doing"), {
		target: { value: "Mow" },
	});
	fireEvent.change(screen.getByLabelText("Points"), { target: { value: "9" } });
	fireEvent.change(screen.getByLabelText("Due"), {
		target: { value: "2026-03-05" },
	});
	fireEvent.change(screen.getByLabelText("How often"), {
		target: { value: "7" },
	});
	fireEvent.click(screen.getByLabelText(/Take turns/));
	fireEvent.click(screen.getByRole("button", { name: "Add chore" }));

	expect(await screen.findByLabelText("Who does “Mow”")).toBeTruthy();
	expect(writes[0]?.body).toEqual({
		title: "Mow",
		points: 9,
		assigneeId: 2,
		dueOn: "2026-03-05",
		recurrence: { everyDays: 7, assignmentMode: "rotate" },
	});
});

test("keeps the form filled in when a chore is refused", async () => {
	render(<AdminScreen />);
	const title = await screen.findByLabelText("What needs doing");

	fireEvent.change(title, { target: { value: "Mow" } });
	fireEvent.change(screen.getByLabelText("Points"), { target: { value: "9" } });
	fireEvent.click(screen.getByRole("button", { name: "Add chore" }));

	expect(await screen.findByText(/Couldn't add the chore/)).toBeTruthy();
	expect(title).toHaveProperty("value", "Mow");
	expect(writes[0]?.body).toHaveProperty("recurrence", null);
});

test("repeats a chore for one member unless turns are chosen", async () => {
	render(<AdminScreen />);

	fireEvent.change(await screen.findByLabelText("What needs doing"), {
		target: { value: "Mow" },
	});
	fireEvent.change(screen.getByLabelText("Points"), { target: { value: "9" } });
	fireEvent.change(screen.getByLabelText("How often"), {
		target: { value: "1" },
	});
	fireEvent.click(screen.getByRole("button", { name: "Add chore" }));

	await waitFor(() =>
		expect(writes[0]?.body).toHaveProperty("recurrence", {
			everyDays: 1,
			assignmentMode: "fixed",
		}),
	);
});

test("explains what to do in a household without members", async () => {
	answers["GET /api/admin/members"] = () => Response.json([]);
	answers["GET /api/admin/chores"] = () => Response.json([]);

	render(<AdminScreen />);

	expect(await screen.findByText(/Add a member/)).toBeTruthy();
	expect(screen.getByText(/Nothing on the chart/)).toBeTruthy();
});

test("names a chore whose assignee is no longer a member", async () => {
	answers["GET /api/admin/chores"] = () =>
		Response.json([{ ...bins, status: "approved", assigneeId: 9 }]);

	render(<AdminScreen />);

	expect(await screen.findByText("Someone else")).toBeTruthy();
});

test("says so when the rate can't be saved", async () => {
	render(<AdminScreen />);

	fireEvent.click(await screen.findByRole("button", { name: "Save rate" }));

	expect(await screen.findByText(/Couldn't save the rate/)).toBeTruthy();
});

test("shows what points are worth at the saved rate", async () => {
	answers["PUT /api/admin/settings"] = () =>
		Response.json({ centsPerPoint: 25 });
	render(<AdminScreen />);

	fireEvent.change(await screen.findByLabelText("Cents per point"), {
		target: { value: "25" },
	});
	fireEvent.click(screen.getByRole("button", { name: "Save rate" }));

	expect(await screen.findByText(/cash in for \$25\.00/)).toBeTruthy();
});

test("says so when the chores can't be loaded", async () => {
	answers = {};

	render(<AdminScreen />);

	await waitFor(() => expect(screen.getByRole("alert")).toBeTruthy());
});

test.each([
	{ decision: "Approve", route: "approve", status: "approved" },
	{ decision: "Reject", route: "reject", status: "rejected" },
])("$decision settles a submitted chore", async (settlement) => {
	const { decision, route, status } = settlement;
	answers[`POST /api/admin/chores/2/${route}`] = () =>
		Response.json({ ...bins, id: 2, title: "Sweep", status });
	render(<AdminScreen />);

	fireEvent.click(
		await screen.findByRole("button", { name: `${decision} “Sweep”` }),
	);

	expect(await screen.findByText(/pproved: “Sweep”/)).toBeTruthy();
	expect(screen.queryByRole("button", { name: /“Sweep”/ })).toBeNull();
});

test("keeps a submitted chore waiting when approval fails", async () => {
	render(<AdminScreen />);

	fireEvent.click(await screen.findByRole("button", { name: /Approve/ }));

	expect(await screen.findByText(/Couldn't update “Sweep”/)).toBeTruthy();
	expect(screen.getByRole("button", { name: /Approve/ })).toBeTruthy();
});

test("marks one cash-out as paid", async () => {
	const request = {
		id: 1,
		points: 30,
		centsPerPoint: 10,
		paid: false,
		memberName: "Sam",
	};
	answers["GET /api/admin/cash-outs"] = () =>
		Response.json([request, { ...request, id: 2, memberName: "Alex" }]);
	answers["POST /api/admin/cash-outs/1/pay"] = () =>
		Response.json({ ...request, paid: true });
	render(<AdminScreen />);

	fireEvent.click(
		await screen.findByRole("button", { name: "Mark Sam's $3.00 as paid" }),
	);

	expect(await screen.findByText(/Marked Sam's cash-out as paid/)).toBeTruthy();
	expect(screen.getByText(/Sam: 30 points for \$3\.00, paid/)).toBeTruthy();

	fireEvent.click(screen.getByRole("button", { name: /Mark Alex's/ }));

	expect(await screen.findByText(/Couldn't mark it as paid/)).toBeTruthy();
});
