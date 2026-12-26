import { useEffect, useRef } from "react";

declare const google: {
	accounts: {
		id: {
			initialize(options: {
				client_id: string;
				callback: (response: { credential: string }) => void;
			}): void;
			renderButton(parent: HTMLElement, options: { type: "standard" }): void;
		};
	};
};

const CLIENT_ID =
	"1003628082166-vf9grmcsq66ok185v62m0jnuqmb7ttfa.apps.googleusercontent.com";

export function GoogleSignIn({
	onToken,
}: {
	onToken: (token: string) => void;
}) {
	const container = useRef<HTMLDivElement>(null);

	useEffect(() => {
		const unmounted = new AbortController();
		const script = document.createElement("script");
		script.src = "https://accounts.google.com/gsi/client";
		script.addEventListener(
			"load",
			() => {
				google.accounts.id.initialize({
					client_id: CLIENT_ID,
					callback: ({ credential }) => onToken(credential),
				});
				if (container.current !== null) {
					google.accounts.id.renderButton(container.current, {
						type: "standard",
					});
				}
			},
			{ signal: unmounted.signal },
		);
		document.head.append(script);
		return () => {
			unmounted.abort();
			script.remove();
		};
	}, [onToken]);

	return <div ref={container} />;
}
