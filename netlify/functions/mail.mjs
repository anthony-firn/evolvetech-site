// Pinned upstream source and license: ../lib/evolve-inbox/SOURCE.json.
// Keep the existing mail store, password and webhook settings across deployments.
import { createInbox } from '../lib/evolve-inbox/src/inbox.mjs';
import { withSecurityHeaders } from '../lib/security-headers.mjs';
import { movedToOwnHost, onlyOnOwnHost } from '../lib/host-gate.mjs';

const defaults = { MAIL_LABEL: 'EvolveTech', MAIL_DOMAIN: 'evolvetech.dev' };
const setting = (name) => globalThis.Netlify?.env.get(name) || process.env[name] || defaults[name] || '';

// Once mail.evolvetech.dev is live (hosting.json), the inbox moves there; the webhook path stays on every host until
// the Forward Email rule names the new host. Mail itself stays in this site's store, so nothing else moves.
export default withSecurityHeaders(onlyOnOwnHost('mail', movedToOwnHost('mail', createInbox({ setting }), { keep: ['/mail/hook/'] })));
export const config = { path: ['/mail', '/mail/*'] };
