"""Camera sharding: every camera id maps to exactly one worker shard, for any shard count,
and the SQL used for pulled streams agrees with the SQL used for pushed frame jobs."""
import uuid

from sqlalchemy import text

from app.db.session import SessionLocal


def test_each_camera_belongs_to_exactly_one_shard(client):
    ids = [str(uuid.uuid4()) for _ in range(300)]
    with SessionLocal() as db:
        for count in (1, 2, 3, 5):
            owners = {}
            for idx in range(count):
                rows = db.execute(text(
                    f"SELECT id FROM unnest(CAST(:ids AS text[])) AS id "
                    f"WHERE mod(abs(hashtext(id)), {count}) = {idx}"), {"ids": ids}).scalars().all()
                for r in rows:
                    assert r not in owners, "camera assigned to two shards"
                    owners[r] = idx
            assert len(owners) == len(ids)
            if count > 1:  # load is spread over all shards
                assert len(set(owners.values())) == count
        # jobs payload expression gives the same text as cameras.id::text
        cid = uuid.uuid4()
        same = db.execute(text("SELECT hashtext(CAST(:u AS uuid)::text) = hashtext(CAST(:j AS jsonb)->>'camera_id')"),
                          {"u": str(cid), "j": f'{{"camera_id": "{cid}"}}'}).scalar()
        assert same
