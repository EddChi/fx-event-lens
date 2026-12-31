-- Gives the Supabase timer a new shared key (docs/hosting.md, "Change the shared key"). Put the
-- key between the quote marks and press Run. Unlike start-alerts.sql it leaves the alerts live
-- or silent, as they were. Delete the snippet afterwards, because it contains the key.

do $$
declare
  k text := btrim('PASTE-FXLENS_API_KEY-HERE');
begin
  if k !~ '^[0-9a-f]{64}$' then
    raise exception 'That is not the key: it should be 64 digits and letters a to f. Nothing was changed.';
  end if;
  delete from vault.secrets where name = 'fxlens_api_key';
  perform vault.create_secret(k, 'fxlens_api_key');
end $$;
