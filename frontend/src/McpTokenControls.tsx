import { type SubmitEvent, useEffect, useState } from "react";
import {
	fetchMcpTokens,
	issueMcpToken,
	type McpToken,
	revokeMcpToken,
} from "./api";

export function McpTokenControls() {
	const [tokens, setTokens] = useState<McpToken[]>([]);
	const [secret, setSecret] = useState("");
	const [message, setMessage] = useState("");
	const [busy, setBusy] = useState(true);

	useEffect(() => {
		let active = true;
		fetchMcpTokens()
			.then((loaded) => {
				if (active) setTokens(loaded);
			})
			.catch(() => {
				if (active) setMessage("Couldn't load access tokens.");
			})
			.finally(() => {
				if (active) setBusy(false);
			});
		return () => {
			active = false;
		};
	}, []);

	async function create(event: SubmitEvent<HTMLFormElement>) {
		event.preventDefault();
		const form = event.currentTarget;
		const name = String(new FormData(form).get("name"));
		setBusy(true);
		setMessage("");
		try {
			const { token, ...info } = await issueMcpToken(name);
			setTokens((previous) => [...previous, info]);
			setSecret(token);
			form.reset();
		} catch {
			setMessage("Couldn't create the access token.");
		} finally {
			setBusy(false);
		}
	}

	async function revoke(token: McpToken) {
		if (!window.confirm(`Revoke access for “${token.name}”?`)) return;
		setBusy(true);
		setMessage("");
		try {
			await revokeMcpToken(token.id);
			setTokens((previous) => previous.filter(({ id }) => id !== token.id));
		} catch {
			setMessage("Couldn't revoke the access token.");
		} finally {
			setBusy(false);
		}
	}

	async function copy() {
		try {
			await navigator.clipboard.writeText(secret);
			setMessage("Token copied.");
		} catch {
			setMessage("Couldn't copy the token. Select and copy it manually.");
		}
	}

	return (
		<>
			<p>Tokens let Claude or Codex manage chores with your admin access.</p>
			<p role="status">{message}</p>
			{tokens.length > 0 && (
				<ul>
					{tokens.map((token) => (
						<li key={token.id}>
							<strong>{token.name}</strong>
							{" · Expires "}
							{new Date(token.expiresAt * 1000).toLocaleDateString()}{" "}
							<button
								type="button"
								className="secondary"
								disabled={busy || Boolean(secret)}
								onClick={() => void revoke(token)}
							>
								Revoke {token.name}
							</button>
						</li>
					))}
				</ul>
			)}
			{secret ? (
				<div>
					<label>
						Access token (shown once)
						<input readOnly value={secret} />
					</label>
					<button type="button" onClick={() => void copy()}>
						Copy token
					</button>
					<button
						type="button"
						className="secondary"
						onClick={() => setSecret("")}
					>
						Dismiss token
					</button>
				</div>
			) : (
				<form onSubmit={(event) => void create(event)}>
					<label>
						Token name
						<input name="name" required maxLength={100} />
					</label>
					<button type="submit" disabled={busy}>
						Create token
					</button>
				</form>
			)}
		</>
	);
}
