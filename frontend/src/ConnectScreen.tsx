import { useEffect, useState } from "react";
import {
	type AuthorizationRequest,
	approveAgent,
	type ConsentDetails,
	previewAgent,
} from "./api";

type Step = "asking" | "sending" | "done" | "failed";

function readRequest(): AuthorizationRequest {
	return Object.fromEntries(new URLSearchParams(window.location.search));
}

export function ConnectScreen() {
	const [details, setDetails] = useState<ConsentDetails | null>(null);
	const [refused, setRefused] = useState(false);
	const [step, setStep] = useState<Step>("asking");

	useEffect(() => {
		let current = true;
		previewAgent(readRequest())
			.then((loaded) => current && setDetails(loaded))
			.catch(() => current && setRefused(true));
		return () => {
			current = false;
		};
	}, []);

	async function allow() {
		setStep("sending");
		try {
			const { redirectUrl } = await approveAgent(readRequest());
			setStep("done");
			window.location.assign(redirectUrl);
		} catch {
			setStep("failed");
		}
	}

	if (refused) {
		return (
			<p role="alert">
				This sign-in link isn't valid. Start again from your agent.
			</p>
		);
	}
	if (details === null) {
		return <p>Checking the request…</p>;
	}
	if (step === "done") {
		return <p role="status">Allowed. You can close this tab.</p>;
	}

	const { host, hostname } = new URL(details.redirectUri);
	const isLocal = hostname === "localhost" || hostname === "127.0.0.1";
	return (
		<section className="connect">
			<h2>Connect an agent?</h2>
			<dl>
				<dt>It calls itself</dt>
				<dd>{details.clientName} (not verified)</dd>
				<dt>Your browser returns to</dt>
				<dd>{isLocal ? `${host}, an app on this computer` : host}</dd>
			</dl>
			<p>
				For up to 14 days it can do what you can with chores: see members and
				chores, create, edit and delete chores, and approve or reject claims. It
				can't pay cash-outs or change the rate.
			</p>
			<p>
				<strong>Only allow this if you just started it yourself.</strong> You
				can disconnect it from Agent access at any time.
			</p>
			{step === "failed" && (
				<p role="alert">Couldn't connect the agent. Try again.</p>
			)}
			<div className="actions">
				<button
					type="button"
					disabled={step === "sending"}
					onClick={() => void allow()}
				>
					Allow
				</button>
				<button
					type="button"
					className="secondary"
					disabled={step === "sending"}
					onClick={() => window.location.assign(details.cancelUrl)}
				>
					Cancel
				</button>
			</div>
		</section>
	);
}
