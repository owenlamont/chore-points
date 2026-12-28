import {
	cleanup,
	fireEvent,
	render,
	screen,
	waitFor,
	within,
} from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import { AdminScreen } from "./AdminScreen";
import type {
	AdminChore,
	AdminScheduledChore,
	MemberChore,
	MemberScheduledChore,
} from "./api";
import { formatDay } from "./labels";
import { MemberScreen } from "./MemberScreen";

const TODAY = "2026-03-02";
const MARCH = "start=2026-02-23&days=42";
const sam = { id: 2, displayName: "Sam" };
const alex = { id: 3, displayName: "Alex" };
const formerMember = { id: 9, displayName: "Robin" };
const open = { status: "open", creditedPoints: null } as const;

const bins: AdminChore = {
	id: 1,
	templateId: null,
	title: "Bins",
	points: 5,
	dueOn: TODAY,
	settled: false,
	canReassign: true,
	canEdit: true,
	assignmentMode: null,
	assignments: [{ ...sam, ...open }],
};
const scheduledSweep: AdminScheduledChore = {
	templateId: 4,
	title: "Sweep",
	points: 8,
	dueOn: "2026-03-09",
	assignees: [sam, alex],
};
const ownBins: MemberChore = {
	id: 1,
	templateId: null,
	title: "Bins",
	points: 5,
	dueOn: TODAY,
	settled: false,
	canSubmit: true,
	coAssigneeNames: ["Alex"],
	...open,
};
const ownScheduledSweep: MemberScheduledChore = {
	templateId: 4,
	title: "Sweep",
	points: 8,
	dueOn: TODAY,
	coAssigneeNames: [],
};

let answers: Record<string, () => Response>;
let requests: string[];

beforeEach(() => {
	vi.useFakeTimers({ toFake: ["Date"], now: new Date(`${TODAY}T01:00:00Z`) });
	requests = [];
	answers = {
		"GET /api/admin/members": () => Response.json([alex, sam]),
		"GET /api/admin/chores": () => Response.json([bins]),
		"GET /api/admin/settings": () => Response.json({ centsPerPoint: 10 }),
		"GET /api/admin/cash-outs": () => Response.json([]),
		[`GET /api/admin/calendar?${MARCH}`]: () =>
			Response.json({ chores: [bins], scheduled: [scheduledSweep] }),
		"GET /api/chores": () => Response.json([ownBins]),
		"GET /api/balance": () =>
			Response.json({
				earnedPoints: 0,
				redeemablePoints: 0,
				requestedPoints: 0,
				centsPerPoint: 10,
			}),
		"GET /api/cash-outs": () => Response.json([]),
		[`GET /api/calendar?${MARCH}`]: () =>
			Response.json({ chores: [ownBins], scheduled: [ownScheduledSweep] }),
	};
	vi.spyOn(globalThis, "fetch").mockImplementation(async (path, init) => {
		const route = `${init?.method ?? "GET"} ${path}`;
		requests.push(route);
		return answers[route]?.() ?? new Response(null, { status: 503 });
	});
});
afterEach(() => {
	cleanup();
	vi.useRealTimers();
});

async function openCalendar(screenUnderTest: React.ReactElement) {
	render(screenUnderTest);
	fireEvent.click(await screen.findByRole("button", { name: "Calendar" }));
	await waitFor(() =>
		expect(screen.getByRole("grid").getAttribute("aria-busy")).toBe("false"),
	);
}

const dayButton = (isoDate: string) =>
	screen.getByRole("button", {
		name: new RegExp(`^${formatDay(isoDate)};`),
	});

const isChosen = (isoDate: string) =>
	dayButton(isoDate).closest("td")?.getAttribute("aria-selected") === "true";

function adminCalendar(chores: AdminChore[]) {
	answers[`GET /api/admin/calendar?${MARCH}`] = () =>
		Response.json({ chores, scheduled: [scheduledSweep] });
}

test("opens on the list, then on this month with today's chores", async () => {
	render(<AdminScreen />);
	expect(await screen.findByRole("heading", { name: "Chores" })).toBeTruthy();
	expect(screen.queryByRole("grid")).toBeNull();

	fireEvent.click(screen.getByRole("button", { name: "Calendar" }));

	expect(
		await screen.findByRole("button", { name: "Edit “Bins”" }),
	).toBeTruthy();
	expect(screen.getByRole("heading", { name: formatDay(TODAY) })).toBeTruthy();
	expect(dayButton(TODAY).getAttribute("aria-current")).toBe("date");
	expect(isChosen(TODAY)).toBe(true);
});

test("shows a scheduled chore without actions", async () => {
	await openCalendar(<AdminScreen />);
	expect(dayButton("2026-03-09").getAttribute("aria-label")).toBe(
		`${formatDay("2026-03-09")}; Sweep, Sam, Alex, Scheduled`,
	);

	fireEvent.click(dayButton("2026-03-09"));

	const scheduled = screen.getByRole("region", {
		name: "Scheduled, not open yet",
	});
	expect(within(scheduled).getByText("Sam, Alex")).toBeTruthy();
	expect(within(scheduled).queryByRole("button")).toBeNull();
	expect(screen.queryByRole("button", { name: /Edit/ })).toBeNull();
});

test("says when a day has no chores", async () => {
	await openCalendar(<AdminScreen />);

	fireEvent.click(dayButton("2026-03-03"));

	expect(
		screen.getByText(`No chores on ${formatDay("2026-03-03")}.`),
	).toBeTruthy();
});

test("shows chores that anyone chosen is on", async () => {
	await openCalendar(<AdminScreen />);
	const people = within(screen.getByRole("group", { name: "Show chores for" }));
	const shown = () =>
		screen
			.getAllByRole("button", { name: /; (Bins|Sweep)/ })
			.map((button) => button.getAttribute("aria-label")?.split("; ")[1]);

	fireEvent.click(people.getByRole("button", { name: "Alex" }));
	expect(shown()).toEqual(["Sweep, Sam, Alex, Scheduled"]);

	fireEvent.click(people.getByRole("button", { name: "Sam" }));
	expect(shown()).toHaveLength(2);

	fireEvent.click(people.getByRole("button", { name: "Sam" }));
	expect(shown()).toHaveLength(1);

	fireEvent.click(people.getByRole("button", { name: "Everyone" }));
	expect(shown()).toHaveLength(2);
});

test("marks each state in words and keeps former members neutral", async () => {
	const sweptBy = (status: "submitted" | "approved" | "expired") => [
		{ ...formerMember, status, creditedPoints: null },
	];
	adminCalendar([
		{ ...bins, id: 5, title: "Mop", assignments: sweptBy("submitted") },
		{ ...bins, id: 6, title: "Dust", assignments: sweptBy("expired") },
		{
			...bins,
			id: 7,
			title: "Mow",
			settled: true,
			assignments: sweptBy("approved"),
		},
		{ ...bins, id: 8, title: "Rake" },
	]);
	await openCalendar(<AdminScreen />);
	const today = within(dayButton(TODAY));

	expect(today.getByText("Robin, waiting")).toBeTruthy();
	expect(today.getByText("Robin, expired")).toBeTruthy();
	expect(today.getByText("Robin, done")).toBeTruthy();
	expect(today.queryByText("Rake")).toBeNull();
	expect(dayButton(TODAY).textContent).toContain("+1 more");
	expect(
		dayButton(TODAY).querySelectorAll('[data-colour="none"]'),
	).toHaveLength(3);
});

test("shows every chore of a day in the week view", async () => {
	answers["GET /api/admin/calendar?start=2026-03-02&days=7"] = () =>
		Response.json({
			chores: [1, 2, 3, 4].map((id) => ({ ...bins, id, title: `Job ${id}` })),
			scheduled: [],
		});
	await openCalendar(<AdminScreen />);

	fireEvent.click(screen.getByRole("button", { name: "Week" }));

	await waitFor(() =>
		expect(within(dayButton(TODAY)).getByText("Job 4")).toBeTruthy(),
	);
	expect(screen.getAllByRole("row")).toHaveLength(2);
	fireEvent.click(screen.getByRole("button", { name: "Next week" }));
	expect(isChosen("2026-03-09")).toBe(true);
});

test("does not call a day free while its chores are loading", async () => {
	await openCalendar(<AdminScreen />);

	fireEvent.click(screen.getByRole("button", { name: "Next month" }));

	expect(dayButton("2026-04-02").getAttribute("aria-label")).toMatch(
		/; loading$/,
	);
	expect(screen.getByText("Loading chores…")).toBeTruthy();
});

test("turns pages by month and comes back to today", async () => {
	await openCalendar(<AdminScreen />);

	fireEvent.click(screen.getByRole("button", { name: "Previous month" }));
	expect(isChosen("2026-02-02")).toBe(true);
	fireEvent.click(screen.getByRole("button", { name: "Today" }));
	expect(isChosen(TODAY)).toBe(true);
	fireEvent.click(screen.getByRole("button", { name: "Next month" }));
	expect(isChosen("2026-04-02")).toBe(true);
});

test.each([
	["ArrowLeft", "2026-03-10"],
	["ArrowRight", "2026-03-12"],
	["ArrowUp", "2026-03-04"],
	["ArrowDown", "2026-03-18"],
	["Home", "2026-03-09"],
	["End", "2026-03-15"],
	["PageUp", "2026-02-11"],
	["PageDown", "2026-04-11"],
])("moves the chosen day and focus with %s", async (key, destination) => {
	await openCalendar(<AdminScreen />);
	fireEvent.click(dayButton("2026-03-11"));

	fireEvent.keyDown(dayButton("2026-03-11"), { key });

	expect(isChosen(destination)).toBe(true);
	expect(document.activeElement).toBe(dayButton(destination));
	expect(
		screen
			.getAllByRole("button", { name: /;/ })
			.filter(({ tabIndex }) => tabIndex === 0),
	).toHaveLength(1);
});

test("ignores other keys and a move to the same day", async () => {
	await openCalendar(<AdminScreen />);

	fireEvent.keyDown(dayButton(TODAY), { key: "a" });
	fireEvent.keyDown(dayButton(TODAY), { key: "Home" });

	expect(isChosen(TODAY)).toBe(true);
});

test("reloads the calendar after an action and keeps its message", async () => {
	answers["DELETE /api/admin/chores/1"] = () => Response.json({ ids: [1] });
	await openCalendar(<AdminScreen />);
	fireEvent.click(await screen.findByRole("button", { name: "Delete “Bins”" }));
	adminCalendar([]);

	fireEvent.click(screen.getByRole("button", { name: "Confirm deletion" }));

	expect(
		await screen.findByText(`No chores on ${formatDay(TODAY)}.`),
	).toBeTruthy();
	expect(screen.getByText("Deleted “Bins”.")).toBeTruthy();
	expect(requests.filter((route) => route.includes("/calendar"))).toHaveLength(
		2,
	);
});

test("lets a member hand in from the calendar", async () => {
	const submitted = { ...ownBins, status: "submitted", canSubmit: false };
	answers["POST /api/chores/1/submit"] = () => Response.json(submitted);
	await openCalendar(<MemberScreen />);
	expect(dayButton(TODAY).getAttribute("aria-label")).toBe(
		`${formatDay(TODAY)}; Bins, With Alex, To do; Sweep, Scheduled`,
	);
	answers[`GET /api/calendar?${MARCH}`] = () =>
		Response.json({
			chores: [submitted, { ...ownBins, id: 3, settled: true }],
			scheduled: [],
		});

	fireEvent.click(screen.getByRole("button", { name: /^Hand in/ }));

	expect(await screen.findByText("Handed in “Bins”.")).toBeTruthy();
	expect(
		await within(dayButton(TODAY)).findByText("With Alex, waiting"),
	).toBeTruthy();
	expect(within(dayButton(TODAY)).getByText("With Alex, done")).toBeTruthy();
});

test("tells a member when a day is free", async () => {
	await openCalendar(<MemberScreen />);

	fireEvent.click(dayButton("2026-03-03"));

	expect(screen.getByText(/^No chores on/)).toBeTruthy();
});

test.each([
	["an admin", <AdminScreen key="admin" />, "/api/admin/calendar"],
	["a member", <MemberScreen key="member" />, "/api/calendar"],
])("tells %s when the calendar can't be loaded", async (_, ui, path) => {
	delete answers[`GET ${path}?${MARCH}`];

	await openCalendar(ui);

	expect(screen.getByRole("alert").textContent).toMatch(
		/Couldn't load the calendar/,
	);
});
