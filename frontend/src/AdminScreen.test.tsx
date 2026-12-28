import {
	act,
	cleanup,
	fireEvent,
	render,
	screen,
	waitFor,
	within,
} from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import { AdminScreen } from "./AdminScreen";
import type { AdminChore } from "./api";

const members = [
	{ id: 2, displayName: "Sam" },
	{ id: 3, displayName: "Alex" },
];
const bins: AdminChore = {
	id: 1,
	templateId: null,
	title: "Take the bins out",
	points: 5,
	dueOn: "2026-03-02",
	settled: false,
	canReassign: true,
	canEdit: true,
	assignmentMode: null,
	assignments: [
		{ id: 2, displayName: "Sam", status: "open", creditedPoints: null },
	],
};

const sweep: AdminChore = {
	...bins,
	id: 2,
	title: "Sweep",
	templateId: 1,
	canReassign: false,
	canEdit: true,
	assignmentMode: "fixed",
	assignments: [
		{ id: 2, displayName: "Sam", status: "submitted", creditedPoints: null },
		{ id: 3, displayName: "Alex", status: "open", creditedPoints: null },
	],
};

let answers: Record<string, () => Response>;
let writes: { route: string; body: unknown }[];

beforeEach(() => {
	writes = [];
	answers = {
		"GET /api/admin/members": () => Response.json(members),
		"GET /api/admin/chores": () => Response.json([bins, sweep]),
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
afterEach(() => {
	cleanup();
	vi.unstubAllGlobals();
});

test("shows a collapsed editor only for open chores", async () => {
	render(<AdminScreen />);
	const edit = await screen.findByLabelText("Edit “Take the bins out”");
	expect(edit.getAttribute("aria-expanded")).toBe("false");
	fireEvent.click(edit);
	expect(edit.getAttribute("aria-expanded")).toBe("true");
	fireEvent.click(edit);
	expect(edit.getAttribute("aria-expanded")).toBe("false");
	expect(screen.getByLabelText("Edit “Sweep”")).toBeTruthy();
	expect(screen.getByText("Not handed in: Alex.")).toBeTruthy();
});

test("moves a chore to the chosen member", async () => {
	answers["PATCH /api/admin/chores/1"] = () =>
		Response.json({
			...bins,
			assignments: [
				{ id: 3, displayName: "Alex", status: "open", creditedPoints: null },
			],
		});
	render(<AdminScreen />);
	fireEvent.click(await screen.findByLabelText("Edit “Take the bins out”"));

	const picker = within(
		await screen.findByRole("group", { name: /Who does “Take the bins/ }),
	);
	fireEvent.click(picker.getByRole("checkbox", { name: "Sam" }));
	fireEvent.click(picker.getByRole("checkbox", { name: "Alex" }));
	fireEvent.click(screen.getByRole("button", { name: "Save" }));

	expect(await screen.findByText(/Saved “Take the bins/)).toBeTruthy();
	expect(writes).toEqual([
		{
			route: "PATCH /api/admin/chores/1",
			body: {
				title: bins.title,
				points: bins.points,
				dueOn: bins.dueOn,
				assigneeIds: [3],
				scope: "this",
			},
		},
	]);
});

test("keeps the assignee when a move is refused", async () => {
	answers["PATCH /api/admin/chores/1"] = () =>
		new Response(null, { status: 409 });
	render(<AdminScreen />);
	fireEvent.click(await screen.findByLabelText("Edit “Take the bins out”"));
	const picker = await screen.findByRole("group", {
		name: /Who does “Take the bins/,
	});

	fireEvent.click(within(picker).getByRole("checkbox", { name: "Alex" }));
	fireEvent.click(screen.getByRole("button", { name: "Save" }));

	expect(await screen.findByText(/Couldn't edit/)).toBeTruthy();
	expect(within(picker).getByRole("checkbox", { name: "Sam" })).toHaveProperty(
		"checked",
		true,
	);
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

	expect(await screen.findByLabelText("Edit “Mow”")).toBeTruthy();
	expect(writes[0]?.body).toEqual({
		title: "Mow",
		points: 9,
		assigneeIds: [2],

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
		Response.json([
			{
				...bins,
				canReassign: false,
				canEdit: true,
				settled: true,
				assignments: [
					{
						id: 9,
						displayName: "Former member",
						status: "approved",
						creditedPoints: 5,
					},
				],
			},
		]);

	render(<AdminScreen />);

	expect(await screen.findByText("Former member")).toBeTruthy();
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
	answers[`POST /api/admin/chores/2/claims/2/${route}`] = () =>
		Response.json({
			...sweep,
			settled: status === "approved",
			assignments: [
				{
					id: 2,
					displayName: "Sam",
					status,
					creditedPoints: status === "approved" ? 5 : null,
				},
			],
		});
	render(<AdminScreen />);

	fireEvent.click(
		await screen.findByRole("button", { name: new RegExp(`${decision} Sam`) }),
	);

	expect(await screen.findByText(/Saved Sam/)).toBeTruthy();
	expect(
		screen.queryByRole("button", { name: /claim for “Sweep”/ }),
	).toBeNull();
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

test("requires a selection for creation and reassignment", async () => {
	render(<AdminScreen />);
	const picker = within(
		await screen.findByRole("group", { name: "Who does it" }),
	);
	fireEvent.change(screen.getByLabelText("What needs doing"), {
		target: { value: "Mow" },
	});
	fireEvent.change(screen.getByLabelText("Points"), { target: { value: "9" } });
	fireEvent.click(picker.getByRole("checkbox", { name: "Sam" }));
	fireEvent.click(screen.getByRole("button", { name: "Add chore" }));
	expect(screen.getByText("Choose at least one assignee.")).toBeTruthy();

	fireEvent.click(screen.getByLabelText("Edit “Take the bins out”"));
	const move = within(
		screen.getByRole("group", { name: /Who does “Take the bins/ }),
	);
	fireEvent.click(move.getByRole("checkbox", { name: "Sam" }));
	fireEvent.click(screen.getByRole("button", { name: "Save" }));
	expect(screen.getAllByText("Choose at least one assignee.")).toHaveLength(2);
	expect(writes).toEqual([]);
});

test("removing recurrence allows several assignees again", async () => {
	render(<AdminScreen />);
	const repeat = await screen.findByLabelText("How often");
	fireEvent.change(repeat, { target: { value: "7" } });
	fireEvent.click(screen.getByLabelText(/Take turns/));
	expect(screen.getByLabelText("Starting member")).toBeTruthy();

	fireEvent.change(repeat, { target: { value: "0" } });
	const picker = within(screen.getByRole("group", { name: "Who does it" }));
	fireEvent.click(picker.getByRole("checkbox", { name: "Alex" }));
	fireEvent.change(screen.getByLabelText("What needs doing"), {
		target: { value: "Mow" },
	});
	fireEvent.change(screen.getByLabelText("Points"), { target: { value: "9" } });
	fireEvent.click(screen.getByRole("button", { name: "Add chore" }));

	await waitFor(() =>
		expect(writes[0]?.body).toMatchObject({
			assigneeIds: [2, 3],
			recurrence: null,
		}),
	);
});

test("edits waiting and recurring chores without resending assignees", async () => {
	answers["PATCH /api/admin/chores/2"] = () =>
		Response.json({ ...sweep, points: 12 });
	render(<AdminScreen />);
	fireEvent.click(await screen.findByLabelText("Edit “Sweep”"));
	const editor = screen.getByRole("button", { name: "Save" }).closest("form");
	expect(editor).not.toBeNull();
	if (!editor) throw new Error("Expected an editor");
	const fields = within(editor);
	expect(fields.queryByRole("checkbox")).toBeNull();
	fireEvent.change(fields.getByLabelText("Points"), {
		target: { value: "12" },
	});
	fireEvent.change(fields.getByLabelText("Apply to"), {
		target: { value: "future" },
	});
	fireEvent.click(fields.getByRole("button", { name: "Save" }));
	expect(await screen.findByText("Saved “Sweep”.")).toBeTruthy();
	expect(writes[0]?.body).toEqual({
		title: "Sweep",
		points: 12,
		dueOn: sweep.dueOn,
		scope: "future",
	});
});

test("confirms recurring deletion and warns about waiting claims", async () => {
	answers["DELETE /api/admin/chores/2"] = () => Response.json({ ids: [2] });
	render(<AdminScreen />);
	const remove = await screen.findByLabelText("Delete “Sweep”");
	expect(remove.getAttribute("aria-expanded")).toBe("false");
	fireEvent.click(remove);
	expect(screen.getByText(/Earned points are kept/)).toBeTruthy();
	expect(screen.getByText(/waiting claims will close/)).toBeTruthy();
	fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
	expect(screen.queryByText(/Earned points are kept/)).toBeNull();
	fireEvent.click(remove);
	fireEvent.change(screen.getByLabelText("Apply to"), {
		target: { value: "future" },
	});
	fireEvent.click(screen.getByRole("button", { name: "Confirm deletion" }));
	expect(await screen.findByText("Deleted “Sweep”.")).toBeTruthy();
	expect(screen.queryByLabelText("Delete “Sweep”")).toBeNull();
	expect(writes[0]).toEqual({
		route: "DELETE /api/admin/chores/2",
		body: { scope: "future" },
	});
});

test("preserves a one-off chore when deletion fails", async () => {
	render(<AdminScreen />);
	fireEvent.click(await screen.findByLabelText("Delete “Take the bins out”"));
	expect(screen.queryByText(/waiting claims will close/)).toBeNull();
	expect(screen.queryByLabelText("Apply to")).toBeNull();
	fireEvent.click(screen.getByRole("button", { name: "Confirm deletion" }));
	expect(await screen.findByText(/Couldn't delete/)).toBeTruthy();
	expect(screen.getByLabelText("Delete “Take the bins out”")).toBeTruthy();
});

test("creates a token, copies it once and revokes it", async () => {
	const token = { id: 1, name: "Agent", expiresAt: 1900000000 };
	answers["GET /api/admin/mcp-tokens"] = () => Response.json([]);
	answers["POST /api/admin/mcp-tokens"] = () =>
		Response.json({ ...token, token: "example-token" });
	answers["DELETE /api/admin/mcp-tokens/1"] = () => Response.json(token);
	const copy = vi.fn().mockResolvedValue(undefined);
	vi.stubGlobal("navigator", { clipboard: { writeText: copy } });
	const confirm = vi.fn().mockReturnValueOnce(false).mockReturnValue(true);
	vi.stubGlobal("confirm", confirm);
	render(<AdminScreen />);
	fireEvent.click(
		await screen.findByRole("button", { name: "Manage access tokens" }),
	);
	fireEvent.change(screen.getByRole("textbox", { name: "Token name" }), {
		target: { value: "Agent" },
	});
	const create = screen.getByRole<HTMLButtonElement>("button", {
		name: "Create token",
	});
	await waitFor(() => expect(create.disabled).toBe(false));
	fireEvent.click(create);
	expect(await screen.findByDisplayValue("example-token")).toBeTruthy();
	fireEvent.click(screen.getByRole("button", { name: "Copy token" }));
	expect(await screen.findByText("Token copied.")).toBeTruthy();
	expect(copy).toHaveBeenCalledWith("example-token");
	fireEvent.click(screen.getByRole("button", { name: "Dismiss token" }));
	expect(screen.queryByDisplayValue("example-token")).toBeNull();
	const revoke = screen.getByRole("button", { name: "Revoke Agent" });
	fireEvent.click(revoke);
	expect(writes).toHaveLength(1);
	fireEvent.click(revoke);
	await waitFor(() =>
		expect(screen.queryByRole("button", { name: "Revoke Agent" })).toBeNull(),
	);
	expect(confirm).toHaveBeenCalledTimes(2);
	expect(writes[1]).toEqual({
		route: "DELETE /api/admin/mcp-tokens/1",
		body: {},
	});
	fireEvent.click(screen.getByRole("button", { name: "Hide access tokens" }));
	expect(screen.queryByRole("textbox", { name: "Token name" })).toBeNull();
});

test("reports token list, issue, copy and revoke errors", async () => {
	const token = { id: 1, name: "Agent", expiresAt: 1900000000 };
	render(<AdminScreen />);
	fireEvent.click(
		await screen.findByRole("button", { name: "Manage access tokens" }),
	);
	expect(await screen.findByText("Couldn't load access tokens.")).toBeTruthy();
	fireEvent.click(screen.getByRole("button", { name: "Hide access tokens" }));
	answers["GET /api/admin/mcp-tokens"] = () => Response.json([token]);
	vi.stubGlobal("confirm", vi.fn().mockReturnValue(true));
	vi.stubGlobal("navigator", {
		clipboard: {
			writeText: vi.fn().mockRejectedValue(new Error("clipboard unavailable")),
		},
	});
	fireEvent.click(screen.getByRole("button", { name: "Manage access tokens" }));
	const revoke = await screen.findByRole<HTMLButtonElement>("button", {
		name: "Revoke Agent",
	});
	await waitFor(() => expect(revoke.disabled).toBe(false));
	fireEvent.click(revoke);
	expect(
		await screen.findByText("Couldn't revoke the access token."),
	).toBeTruthy();
	fireEvent.change(screen.getByRole("textbox", { name: "Token name" }), {
		target: { value: "Agent" },
	});
	const create = screen.getByRole("button", { name: "Create token" });
	fireEvent.click(create);
	expect(
		await screen.findByText("Couldn't create the access token."),
	).toBeTruthy();
	answers["POST /api/admin/mcp-tokens"] = () =>
		Response.json({ ...token, id: 2, token: "example-token" });
	fireEvent.click(create);
	fireEvent.click(await screen.findByRole("button", { name: "Copy token" }));
	expect(await screen.findByText(/Select and copy it manually/)).toBeTruthy();
});

test.each([200, 503])(
	"ignores token list HTTP %s after closing controls",
	async (status) => {
		const pending = Promise.withResolvers<Response>();
		render(<AdminScreen />);
		const open = await screen.findByRole("button", {
			name: "Manage access tokens",
		});
		vi.mocked(fetch).mockImplementationOnce(() => pending.promise);
		fireEvent.click(open);
		fireEvent.click(screen.getByRole("button", { name: "Hide access tokens" }));
		await act(async () => {
			pending.resolve(Response.json([], { status }));
			await pending.promise;
		});
		expect(screen.queryByRole("textbox", { name: "Token name" })).toBeNull();
		expect(screen.queryByText("Couldn't load access tokens.")).toBeNull();
	},
);

async function editFutureBins(assignmentMode: "fixed" | "rotate") {
	const chore = { ...bins, templateId: 1, assignmentMode };
	answers["GET /api/admin/chores"] = () => Response.json([chore]);
	answers["PATCH /api/admin/chores/1"] = () => Response.json(chore);
	render(<AdminScreen />);
	fireEvent.click(await screen.findByLabelText("Edit “Take the bins out”"));
	fireEvent.change(screen.getByLabelText("Apply to"), {
		target: { value: "future" },
	});
}

test("sends unchanged assignees when editing a fixed series", async () => {
	await editFutureBins("fixed");
	fireEvent.click(screen.getByRole("button", { name: "Save" }));

	expect(await screen.findByText(/Saved “Take the bins/)).toBeTruthy();
	expect(writes[0]?.body).toMatchObject({ scope: "future", assigneeIds: [2] });
});

test("explains that future turns can't be reassigned", async () => {
	await editFutureBins("rotate");
	const picker = screen.getByRole("group", { name: /Who does “Take the bins/ });
	fireEvent.click(within(picker).getByRole("checkbox", { name: "Alex" }));
	fireEvent.click(screen.getByRole("button", { name: "Save" }));

	expect(await screen.findByText(/Future turns keep their order/)).toBeTruthy();
	expect(writes).toEqual([]);
});
