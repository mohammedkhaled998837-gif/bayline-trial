-- The desk answers a carrier's call with the promises that carrier has standing, and until
-- now they were only reachable one facility at a time, which is the wrong shape for a caller
-- who owes money at three yards. The index carries the day as well so the list comes out in
-- the order the caller will ask about it.

CREATE INDEX promises_carrier ON promises (carrier_id, promised_for);
