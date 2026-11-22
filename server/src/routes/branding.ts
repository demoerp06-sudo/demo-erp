import { Router, Response } from 'express';
import { query, queryOne, execute } from '../database/pgDb';
import { authenticate, AuthRequest, requireRoles } from '../middleware/auth';
import { logAudit } from '../middleware/audit';

export const brandingRouter = Router();

const FIELDS = { collegeName: 80, tagline: 40, campusName: 60 } as const;
const MAX_LOGO_CHARS = 400_000;

let ready: Promise<void> | null = null;
const ensureTable = () => (ready ??= execute(`CREATE TABLE IF NOT EXISTS app_settings (key VARCHAR(64) PRIMARY KEY, value TEXT NOT NULL, updated_at TIMESTAMPTZ DEFAULT NOW())`).then(() => undefined));

const readAll = async () => {
  await ensureTable();
  const rows = await query<{ key: string; value: string }>(`SELECT key, value FROM app_settings WHERE key LIKE 'brand.%'`);
  const out: Record<string, string> = {};
  rows.forEach((r) => { out[r.key.slice(6)] = r.value; });
  return out;
};

// Public: the login screen needs the name and logo before anyone signs in.
brandingRouter.get('/', async (_req, res: Response) => {
  try { return res.json({ branding: await readAll() }); } catch (e: any) { return res.status(500).json({ error: e.message }); }
});

brandingRouter.put('/', authenticate, requireRoles('ADMIN', 'PRINCIPAL'), async (req: AuthRequest, res: Response) => {
  try {
    await ensureTable();
    const body = req.body || {};
    const updates: [string, string][] = [];
    for (const [k, max] of Object.entries(FIELDS)) {
      if (body[k] === undefined) continue;
      const v = String(body[k]).trim();
      if (!v) return res.status(400).json({ error: `${k === 'collegeName' ? 'College name' : k === 'tagline' ? 'Tagline' : 'Campus name'} cannot be empty.` });
      if (v.length > max) return res.status(400).json({ error: `Keep it under ${max} characters.` });
      updates.push([k, v]);
    }
    if (body.logo !== undefined) {
      const logo = String(body.logo);
      if (logo && !/^data:image\/(png|jpeg|webp);base64,[A-Za-z0-9+/=]+$/.test(logo)) return res.status(400).json({ error: 'Upload a PNG, JPG or WebP image.' });
      if (logo.length > MAX_LOGO_CHARS) return res.status(400).json({ error: 'That logo is too large. Use an image under 250 KB.' });
      updates.push(['logo', logo]);
    }
    for (const [k, v] of updates) {
      if (v === '' ) await execute(`DELETE FROM app_settings WHERE key = $1`, [`brand.${k}`]);
      else await execute(`INSERT INTO app_settings (key, value, updated_at) VALUES ($1, $2, NOW()) ON CONFLICT (key) DO UPDATE SET value = excluded.value, updated_at = NOW()`, [`brand.${k}`, v]);
    }
    await logAudit(req, 'BRANDING_UPDATED', 'app_settings', 'brand', { fields: updates.map(([k]) => k) });
    return res.json({ success: true, branding: await readAll() });
  } catch (e: any) { return res.status(500).json({ error: e.message }); }
});
