from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from db import get_db
from routers.cases import get_case_or_404
from schemas import GraphOut
from views import build_graph

router = APIRouter(tags=["graph"])


@router.get("/cases/{case_id}/graph", response_model=GraphOut)
def get_graph(case_id: str, db: Session = Depends(get_db)):
    """Evidence + entity nodes and their edges, UI-neutral (no positions or colours).
    edge_type: mentioned_in (entity -> file), relation (entity -> entity, label = predicate),
    contradiction (file <-> file, from a contradiction finding), possible_link (between entities, or files when
    the link is between events; from a link finding; an inference, never a merge)."""
    get_case_or_404(db, case_id)
    nodes, edges = build_graph(db, case_id)
    return GraphOut(case_id=case_id, nodes=nodes, edges=edges)
