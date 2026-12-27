import * as v from "valibot";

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
	assigneeId: v.number(),
	dueOn: v.string(),
	status: v.picklist(["open", "submitted", "approved", "rejected", "expired"]),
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
export type Chore = v.InferOutput<typeof choreSchema>;
export type Settings = v.InferOutput<typeof settingsSchema>;
export type Balance = v.InferOutput<typeof balanceSchema>;
export type CashOut = v.InferOutput<typeof cashOutSchema>;
export type MemberCashOut = v.InferOutput<typeof memberCashOutSchema>;
export type NewChore = Pick<
	Chore,
	"title" | "points" | "assigneeId" | "dueOn"
> & {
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
	write?: { method: "POST" | "PUT" | "PATCH"; body: unknown },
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
	request("/api/admin/chores", v.array(choreSchema));

export const createChore = (body: NewChore) =>
	request("/api/admin/chores", choreSchema, { method: "POST", body });

export const reassignChore = (choreId: number, assigneeId: number) =>
	request(`/api/admin/chores/${choreId}`, choreSchema, {
		method: "PATCH",
		body: { assigneeId },
	});

export const fetchSettings = () =>
	request("/api/admin/settings", settingsSchema);

export const updateSettings = (body: Settings) =>
	request("/api/admin/settings", settingsSchema, { method: "PUT", body });

export const approveChore = (choreId: number) =>
	request(`/api/admin/chores/${choreId}/approve`, choreSchema, {
		method: "POST",
		body: {},
	});

export const rejectChore = (choreId: number) =>
	request(`/api/admin/chores/${choreId}/reject`, choreSchema, {
		method: "POST",
		body: {},
	});

export const fetchCashOuts = () =>
	request("/api/admin/cash-outs", v.array(memberCashOutSchema));

export const payCashOut = (cashOutId: number) =>
	request(`/api/admin/cash-outs/${cashOutId}/pay`, memberCashOutSchema, {
		method: "POST",
		body: {},
	});

export const fetchOwnChores = () =>
	request("/api/chores", v.array(choreSchema));

export const submitChore = (choreId: number) =>
	request(`/api/chores/${choreId}/submit`, choreSchema, {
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
