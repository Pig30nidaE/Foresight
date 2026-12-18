from sqlalchemy import ARRAY, Text, case, cast, func


def paper_summary(paper):
    # Legacy manuscripts can contain either SQL NULL or JSON null. JSONB subtraction
    # on a scalar fails; leave those rows without a paper rather than dropping them.
    detail = cast(["notes", "discussion", "variation", "variation_ply"], ARRAY(Text))
    return case((func.jsonb_typeof(paper) == "object", paper.op("-")(detail))).label("paper")
