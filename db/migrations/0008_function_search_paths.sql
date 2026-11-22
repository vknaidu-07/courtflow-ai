-- Address the security advisor findings without changing applied migrations.
ALTER FUNCTION public.classification_rank(text) SET search_path = public;
ALTER FUNCTION public.prevent_audit_mutation() SET search_path = public;
