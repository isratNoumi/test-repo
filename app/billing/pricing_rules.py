"""Summaries for saved pricing rules."""


class PricingRuleDesigner:
    def calculate_summary(self, expression):
        return {"value": eval(expression)}
