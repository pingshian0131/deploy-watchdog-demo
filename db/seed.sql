-- Demo data. ON CONFLICT keeps it idempotent.
INSERT INTO products (slug, name, description, price_cents, featured) VALUES
  ('down-parka',     'Down parka',      'Hooded parka rated to -30 °C.',                 32900, true),
  ('merino-base',    'Merino base layer','Lightweight wool that stays warm when damp.',   8900, true),
  ('snow-boots',     'Snow boots',      'Insulated, waterproof, with removable liners.', 18900, true),
  ('trail-crampons', 'Trail crampons',  'Stainless spikes for icy paths.',                5900, false),
  ('thermos',        'Steel thermos',   'Keeps tea hot for 24 hours.',                    3900, false),
  ('headlamp',       'Headlamp',        '400 lumens, rechargeable.',                      4900, false)
ON CONFLICT (slug) DO NOTHING;

INSERT INTO plans (name, price_cents, perks, sort_order) VALUES
  ('Starter',    900,  'Free shipping over $50|Member pricing',                         1),
  ('Expedition', 2900, 'Free shipping on everything|Member pricing|Gear repair credit', 2)
ON CONFLICT (name) DO NOTHING;
