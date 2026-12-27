def evaluate_eligibility(
    *,
    batch: int,
    cgpa: float,
    min_cgpa: float,
    eligible_batches: list[int],
) -> tuple[bool, str | None]:
    if eligible_batches and batch not in eligible_batches:
        return False, f"This drive is open to batches {', '.join(map(str, eligible_batches))}."
    if cgpa < min_cgpa:
        return False, f"Minimum CGPA is {min_cgpa:.1f}; your CGPA is {cgpa:.1f}."
    return True, None
