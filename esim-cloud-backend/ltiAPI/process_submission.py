import json

from .compare import compare_results


def compute_weighted_score(comparison_result, sim_params, rubric_weights=None):
    weights = rubric_weights or {}
    default_weight = 1
    total_weight = sum(
        weights.get(param, default_weight) for param in sim_params)
    if total_weight == 0:
        total_weight = 1

    rubric_breakdown = {}

    if comparison_result == "Same Values":
        for param in sim_params:
            w = weights.get(param, default_weight)
            rubric_breakdown[param] = {
                'status': 'same', 'weight': w, 'points': w}
        return 1, rubric_breakdown

    earned = 0
    for param in sim_params:
        w = weights.get(param, default_weight)
        if param in comparison_result['same']:
            status, points = 'same', w
        elif param in comparison_result['different']:
            status, points = 'different', 0
        elif param in comparison_result['missing']:
            status, points = 'missing', 0
        else:
            status, points = 'unknown', 0
        earned += points
        rubric_breakdown[param] = {
            'status': status, 'weight': w, 'points': points}

    score = earned / total_weight
    return score, rubric_breakdown


def process_submission(expected_simulation, given_simulation, sim_params,
                        rubric_weights=None):
    sim_params = sim_params or []
    comparison_result = compare_results(
        expected_simulation, given_simulation, sim_params)
    score, rubric_breakdown = compute_weighted_score(
        comparison_result, sim_params, rubric_weights)
    return score, comparison_result, rubric_breakdown


def arduino_eval(original_data, student_data, con_weight, max_score):
    evaluated = True
    original_data = original_data.replace("\'", "\"")
    student_data = student_data.replace("\'", "\"")
    original_data = json.loads(original_data)
    student_data = json.loads(student_data)
    key = list(original_data.keys())[0]
    org_hexvals = list(original_data[key]['hexVals'])
    st_hexvals = list(student_data[key]['hexVals'])
    org_pins = list(original_data[key]['pinConnected'])
    st_pins = list(student_data[key]['pinConnected'])
    common_pins = list(set(org_pins).intersection(st_pins))
    if int(len(org_hexvals)) > int(len(st_hexvals)):
        evaluated = False
        return 0, evaluated
    con_weightage = (((len(common_pins)/len(org_pins)) * con_weight)/100) \
        * (max_score)
    count = 0
    for i in range(int(len(org_hexvals))):
        if st_hexvals[i] == org_hexvals[i]:
            count += 1
    code_weightage = (((count/len(org_hexvals)) * (100-con_weight))/100) \
        * (max_score)
    return round(con_weightage+code_weightage, 2), evaluated
