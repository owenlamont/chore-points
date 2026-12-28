import { act, renderHook } from "@testing-library/react";
import { expect, test } from "vitest";
import type { Period } from "./calendarDates";
import { useCalendar } from "./useCalendar";

test("ignores an answer for weeks no longer shown", async () => {
	const requests: PromiseWithResolvers<string>[] = [];
	const load = (_period: Period) => {
		const request = Promise.withResolvers<string>();
		requests.push(request);
		return request.promise;
	};
	const chores: unknown[] = [];
	const { result } = renderHook(() => useCalendar(load, chores));
	act(() => result.current.setDay("2030-06-15"));

	await act(async () => requests[1]?.resolve("June"));
	await act(async () => requests[0]?.resolve("this month"));

	expect(result.current.calendar).toBe("June");
});
