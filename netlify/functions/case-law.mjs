// Stateless public CourtListener feed relay; private research stays in the browser.
import handler from '../lib/open-case-law/search.mjs';
import { withSecurityHeaders } from '../lib/security-headers.mjs';
import { onlyOnOwnHost } from '../lib/host-gate.mjs';

export default withSecurityHeaders(onlyOnOwnHost('case-law', handler));
export const config = {path:'/api/case-law/search'};
