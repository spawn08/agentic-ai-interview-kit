from graph import should_continue
from state import ResearchState

s = ResearchState(iteration=1, max_iterations=2, gaps=["missing baseline"], token_budget=1000)
assert should_continue(s) == "deepen"
s.tokens_used = 800
assert should_continue(s) == "report"
s.tokens_used, s.iteration = 0, 2
assert should_continue(s) == "report"
s.iteration, s.gaps = 1, []
assert should_continue(s) == "report"
print("Stop rules OK")
