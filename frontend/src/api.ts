import * as v from "valibot";
import type { Period } from "./calendarDates";

const userSchema = v.object({
	id: v.number(),
	displayName: v.string(),
	role: v.picklist(["admin", "member"]),
});
const memberSchema = v.object({ id: v.number(), displayName: v.string() });
const choreSchema = v.object({
	id: v.number(),
	templateId: v.nullable(v.number()),
	title: v.string(),
	points: v.number(),
	dueOn: v.string(),
	settled: v.boolean(),
});
const claimSchema = v.object({
	status: v.picklist(["open", "submitted", "approved", "rejected", "expired"]),
	creditedPoints: v.nullable(v.number()),
});
const assignmentSchema = v.object({
	...memberSchema.entries,
	...claimSchema.entries,
});
const adminChoreSchema = v.object({
	...choreSchema.entries,
	assignments: v.array(assignmentSchema),
	canReassign: v.boolean(),
	canEdit: v.boolean(),
	assignmentMode: v.nullable(v.picklist(["fixed", "rotate"])),
});
const memberChoreSchema = v.object({
	...choreSchema.entries,
	...claimSchema.entries,
	canSubmit: v.boolean(),
	coAssigneeNames: v.array(v.string()),
});
const scheduledSchema = v.object({
	templateId: v.number(),
	title: v.string(),
	points: v.number(),
	dueOn: v.string(),
});
const adminScheduledSchema = v.object({
	...scheduledSchema.entries,
	assignees: v.array(memberSchema),
});
const memberScheduledSchema = v.object({
	...scheduledSchema.entries,
	coAssigneeNames: v.array(v.string()),
});
const adminCalendarSchema = v.object({
	chores: v.array(adminChoreSchema),
	scheduled: v.array(adminScheduledSchema),
});
const memberCalendarSchema = v.object({
	chores: v.array(memberChoreSchema),
	scheduled: v.array(memberScheduledSchema),
});
const settingsSchema = v.object({ centsPerPoint: v.number() });

const balanceSchema = v.object({
	earnedPoints: v.number(),
	redeemablePoints: v.number(),
	requestedPoints: v.number(),
	centsPerPoint: v.number(),
});
const cashOutSchema = v.object({
	id: v.number(),
	points: v.number(),
	centsPerPoint: v.number(),
	paid: v.boolean(),
});
const memberCashOutSchema = v.object({
	...cashOutSchema.entries,
	memberName: v.string(),
});

export type User = v.InferOutput<typeof userSchema>;
export type Member = v.InferOutput<typeof memberSchema>;
export type Claim = v.InferOutput<typeof claimSchema>;
export type AdminChore = v.InferOutput<typeof adminChoreSchema>;
export type MemberChore = v.InferOutput<typeof memberChoreSchema>;
export type AdminScheduledChore = v.InferOutput<typeof adminScheduledSchema>;
export type MemberScheduledChore = v.InferOutput<typeof memberScheduledSchema>;
export type Settings = v.InferOutput<typeof settingsSchema>;
export type Balance = v.InferOutput<typeof balanceSchema>;
export type CashOut = v.InferOutput<typeof cashOutSchema>;
export type MemberCashOut = v.InferOutput<typeof memberCashOutSchema>;
export type NewChore = Pick<AdminChore, "title" | "points" | "dueOn"> & {
	assigneeIds: number[];
	recurrence: {
		everyDays: number;
		assignmentMode: "fixed" | "rotate";
	} | null;
};

export class ApiError extends Error {
	override name = "ApiError";
	readonly status: number;

	constructor(status: number) {
		super(`The API answered with HTTP ${status}`);
		this.status = status;
	}
}

const TOKEN_KEY = "googleIdToken";

export function readToken(): string | null {
	return sessionStorage.getItem(TOKEN_KEY);
}

export function storeToken(token: string): void {
	sessionStorage.setItem(TOKEN_KEY, token);
}

export function clearToken(): void {
	sessionStorage.removeItem(TOKEN_KEY);
}

/** Emits "signed-out" when the API rejects the token on any request. */
export const sessionEvents = new EventTarget();

async function request<TOutput>(
	path: string,
	schema: v.GenericSchema<unknown, TOutput>,
	write?: { method: "POST" | "PUT" | "PATCH" | "DELETE"; body: unknown },
): Promise<TOutput> {
	const authorization = { Authorization: `Bearer ${readToken() ?? ""}` };
	const response = await fetch(
		path,
		write
			? {
					method: write.method,
					headers: { ...authorization, "Content-Type": "application/json" },
					body: JSON.stringify(write.body),
				}
			: { headers: authorization },
	);
	if (response.status === 401) {
		clearToken();
		sessionEvents.dispatchEvent(new Event("signed-out"));
	}
	if (!response.ok) {
		throw new ApiError(response.status);
	}
	return v.parse(schema, await response.json());
}

export const fetchCurrentUser = () => request("/api/me", userSchema);

export const fetchMembers = () =>
	request("/api/admin/members", v.array(memberSchema));

export const fetchChores = () =>
	request("/api/admin/chores", v.array(adminChoreSchema));

export const fetchAdminCalendar = ({ start, days }: Period) =>
	request(
		`/api/admin/calendar?start=${start}&days=${days}`,
		adminCalendarSchema,
	);

export const fetchMemberCalendar = ({ start, days }: Period) =>
	request(`/api/calendar?start=${start}&days=${days}`, memberCalendarSchema);

export const createChore = (body: NewChore) =>
	request("/api/admin/chores", adminChoreSchema, { method: "POST", body });

export const editChore = (
	choreId: number,
	body: Partial<Omit<NewChore, "recurrence">> & { scope?: "this" | "future" },
) =>
	request(`/api/admin/chores/${choreId}`, adminChoreSchema, {
		method: "PATCH",
		body,
	});

export const fetchSettings = () =>
	request("/api/admin/settings", settingsSchema);

export const updateSettings = (body: Settings) =>
	request("/api/admin/settings", settingsSchema, { method: "PUT", body });

export const decideClaim = (
	choreId: number,
	memberId: number,
	decision: "approve" | "reject",
) =>
	request(
		`/api/admin/chores/${choreId}/claims/${memberId}/${decision}`,
		adminChoreSchema,
		{
			method: "POST",
			body: {},
		},
	);

export const fetchCashOuts = () =>
	request("/api/admin/cash-outs", v.array(memberCashOutSchema));

export const payCashOut = (cashOutId: number) =>
	request(`/api/admin/cash-outs/${cashOutId}/pay`, memberCashOutSchema, {
		method: "POST",
		body: {},
	});

export const fetchOwnChores = () =>
	request("/api/chores", v.array(memberChoreSchema));

export const submitChore = (choreId: number) =>
	request(`/api/chores/${choreId}/submit`, memberChoreSchema, {
		method: "POST",
		body: {},
	});

export const fetchBalance = () => request("/api/balance", balanceSchema);

export const fetchOwnCashOuts = () =>
	request("/api/cash-outs", v.array(cashOutSchema));

export const requestCashOut = (points: number) =>
	request("/api/cash-outs", cashOutSchema, {
		method: "POST",
		body: { points },
	});

export const deleteChore = (id: number, scope: "this" | "future") =>
	request(`/api/admin/chores/${id}`, v.object({ ids: v.array(v.number()) }), {
		method: "DELETE",
		body: { scope },
	});

/** The raw query an agent opened `/connect` with, which the server validates. */
export type AuthorizationRequest = Record<string, string>;

const consentSchema = v.object({
	clientName: v.string(),
	redirectUri: v.string(),
	cancelUrl: v.string(),
});
const agentSchema = v.object({
	id: v.number(),
	name: v.string(),
	signedInAt: v.number(),
	expiresAt: v.number(),
});
export type ConsentDetails = v.InferOutput<typeof consentSchema>;
export type Agent = v.InferOutput<typeof agentSchema>;

export const previewAgent = (body: AuthorizationRequest) =>
	request("/api/admin/agents/preview", consentSchema, { method: "POST", body });

export const approveAgent = (body: AuthorizationRequest) =>
	request("/api/admin/agents", v.object({ redirectUrl: v.string() }), {
		method: "POST",
		body,
	});

export const fetchAgents = () =>
	request("/api/admin/agents", v.array(agentSchema));

export const disconnectAgent = (id: number) =>
	request(`/api/admin/agents/${id}`, agentSchema, {
		method: "DELETE",
		body: {},
	});
