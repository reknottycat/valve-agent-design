"""Read-only, byte-bound reload of the frozen DN200 research data.

The reviewed lock authenticates originals, not physical truth. No archived
builder/property generator/solver is imported or run. Missing standard bodies
remain explicit holds, independently of the arithmetic and record checks.
"""
from __future__ import annotations

import ast
from collections import Counter
from decimal import Decimal as D, localcontext
import hashlib
import importlib.util
import json
import math
import os
from pathlib import Path, PurePosixPath
import stat

from research_formula_contract import contract_audit

ROOT = Path(__file__).resolve().parents[2]
EVIDENCE = ROOT / 'framework/evidence/data-revalidation/v1.0.0'
LOCK = EVIDENCE / 'baseline.lock.json'
LOCK_SHA256 = '88b143e2e982ee65acba5556cd2f4f22cb87ce2521949469858fd88dc34f93f0'
MAX_BYTES = 64 * 1024 * 1024  # Read limit; not an engineering criterion.


class DataError(ValueError):
    pass


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def _pairs(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise DataError('DUPLICATE_JSON_KEY')
        result[key] = value
    return result


def _bad_number(_):
    raise DataError('NONFINITE_JSON_NUMBER')


def _float(value):
    parsed = float(value)
    if not math.isfinite(parsed):
        raise DataError('NONFINITE_JSON_NUMBER')
    return parsed


def parse_json(raw):
    return json.loads(raw, object_pairs_hook=_pairs, parse_constant=_bad_number,
                      parse_float=_float)


def read_relative(root, relative):
    """Read one bounded regular file; never follow an escaping path or device."""
    rel = PurePosixPath(relative)
    if (not relative or rel.is_absolute() or '..' in rel.parts or '\\' in relative
            or rel.as_posix() != relative):
        raise DataError('UNSAFE_RELATIVE_PATH')
    if root is None:
        raise FileNotFoundError(relative)
    root = Path(root).resolve()
    target = root.joinpath(*rel.parts)
    if not target.resolve().is_relative_to(root):
        raise DataError('PATH_ESCAPES_INPUT_ROOT')
    fd = os.open(target, os.O_RDONLY | os.O_NONBLOCK | getattr(os, 'O_NOFOLLOW', 0))
    with os.fdopen(fd, 'rb') as stream:
        info = os.fstat(stream.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_size > MAX_BYTES:
            raise DataError('UNSAFE_OR_OVERSIZED_FILE')
        raw = stream.read(MAX_BYTES + 1)
    if len(raw) > MAX_BYTES:
        raise DataError('OVERSIZED_FILE')
    return raw


def capture(root, pins):
    """Return only authenticated bytes; reports contain relative paths only."""
    files, rows = {}, []
    for name, expected in sorted(pins.items()):
        row = {'path': name, 'expected_sha256': expected, 'actual_sha256': None}
        try:
            raw = read_relative(root, name)
            row.update(actual_sha256=digest(raw), bytes=len(raw))
            row['status'] = 'VERIFIED' if row['actual_sha256'] == expected else 'WRONG_BYTES'
            if row['status'] == 'VERIFIED':
                files[name] = raw
        except FileNotFoundError:
            row['status'] = 'MISSING'
        except (OSError, ValueError, RuntimeError):
            row['status'] = 'UNREADABLE_OR_UNSAFE'
        rows.append(row)
    return files, {'expected': len(pins), 'verified': len(files),
                   'counts': dict(Counter(row['status'] for row in rows)), 'files': rows}


def load_lock(evidence=EVIDENCE):
    raw = read_relative(evidence, LOCK.name)
    if digest(raw) != LOCK_SHA256:
        raise DataError('PRODUCTION_DATA_LOCK_SHA256_MISMATCH')
    locked = parse_json(raw)
    if locked.get('schema') != 'valve.data_baseline_lock/v1':
        raise DataError('DATA_LOCK_SCHEMA_MISMATCH')
    return locked


def _literal_assignments(raw, names):
    """Read constants without importing code that can build or start a solver."""
    found = {}
    for node in ast.parse(raw).body:
        if isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name) and target.id in names:
                    if target.id in found:
                        raise DataError('DUPLICATE_LITERAL_ASSIGNMENT')
                    found[target.id] = ast.literal_eval(node.value)
    if set(found) != set(names):
        raise DataError('REQUIRED_LITERAL_ASSIGNMENT_MISSING')
    return found


def property_arithmetic(temperature, salinity):
    """Independent Decimal evaluation of the equations in the pinned archive.

    This replays archived coefficients; it is not a new primary-paper review.
    g/kg is converted to kg/kg, not to PSU. Pressure correction is absent.
    """
    t, s = D(str(temperature)), D(str(salinity)) * D('0.001')
    if not (t.is_finite() and s.is_finite() and 0 <= t <= 50 and D('.03') <= s <= D('.04')):
        raise DataError('PROPERTY_CORRELATION_SCOPE')
    water = (((D('-4.657e-8') * t + D('2.261e-5')) * t
              + D('-0.006162')) * t + D('0.02034')) * t + D('999.9')
    salt = s * (D('802') + t * (D('-2.001') + t * (D('0.01677') + t * D('-3.060e-5'))))
    rho = water + salt - D('1.613e-5') * s * s * t * t
    mu_water = D('4.2844e-5') + 1 / (D('.157') * (t + D('64.993'))**2 - D('91.296'))
    a = D('1.541') + t * (D('.01998') + t * D('-9.52e-5'))
    b = D('7.974') + t * (D('-.07561') + t * D('.0004724'))
    mu = mu_water * (1 + a * s + b * s * s)
    return rho, mu, mu / rho


def audit_properties(data, plan, property_code_sha256):
    columns = ('density_kg_m3', 'dynamic_viscosity_Pa_s', 'kinematic_viscosity_m2_s')
    if (data.get('script_sha256') != property_code_sha256
            or data.get('status') != 'EXPLICIT_ASSUMED_STUDY_COMPOSITION'
            or data.get('manufacturing_authorized') is not False):
        raise DataError('PROPERTY_DATA_CONTEXT_MISMATCH')
    expected = {(t, s) for t in (0, 20, 50) for s in (30, 35, 40)}
    seen, maxima, selected = set(), {key: D(0) for key in columns}, None
    state = plan['selected_study_property_state']
    with localcontext() as context:
        context.prec = 50
        for row in data['rows']:
            point = (row['temperature_C'], row['reference_composition_salinity_g_kg'])
            if point not in expected or point in seen:
                raise DataError('PROPERTY_GRID_DUPLICATE_OR_UNKNOWN')
            seen.add(point)
            if (row['reference_pressure_MPa_absolute'] != .101325
                    or row['actual_seawater_measurement'] is not False
                    or row['pressure_correction_applied'] is not False):
                raise DataError('PROPERTY_STATE_OR_MEASUREMENT_MISMATCH')
            calculated = property_arithmetic(*point)
            for key, value in zip(columns, calculated):
                difference = abs(D(str(row[key])) - value)
                if difference > max(D('1e-15'), abs(value) * D('1e-12')):
                    raise DataError('PROPERTY_ARITHMETIC_MISMATCH:' + key)
                maxima[key] = max(maxima[key], difference / abs(value))
            if point == (state['temperature_C'], state['salinity_g_kg']):
                selected = row
        if seen != expected or selected is None:
            raise DataError('PROPERTY_GRID_INCOMPLETE')
    if any(selected[key] != state[key] for key in columns):
        raise DataError('PLAN_PROPERTY_DATA_MISMATCH')
    if selected['reference_pressure_MPa_absolute'] != state['pressure_MPa_absolute']:
        raise DataError('PLAN_PROPERTY_PRESSURE_MISMATCH')
    return {'status': 'ARCHIVED_CORRELATION_ARITHMETIC_REPLAYED', 'rows_verified': 9,
            'values_verified': 27, 'maximum_relative_difference': {k: str(v) for k, v in maxima.items()},
            'primary_paper_or_table_rechecked': False, 'actual_measurement': False,
            'original_generator_executed': False, 'pressure_correction_applied': False,
            'minus_2C_status': 'PHASE_AND_CORRELATION_DOMAIN_UNRESOLVED'}


def _quantity(value, unit, role):
    return {'value': value, 'unit': unit, 'role': role}


def source_projection(locked, repo_files, r1_files, candidate):
    """Reviewed mapping of exact archived fields to quantity roles and scope."""
    paths = locked['paths']
    plan = parse_json(repo_files[paths['flow_plan']])
    data = parse_json(r1_files[paths['property_data']])
    basis = parse_json(r1_files[paths['research_basis']])
    driver = _literal_assignments(repo_files[paths['legacy_driver']], {'Q_M3H', 'TOL'})
    if (plan['target'] != locked['model_id'] or basis['target']['designation'] != locked['model_id']
            or basis['target']['medium'] != 'seawater' or plan['manufacturing_authorized'] is not False
            or plan['selected_study_property_state']['actual_duty_or_measurement'] is not False
            or plan['selected_study_property_state']['pressure_correction_implemented'] is not False):
        raise DataError('RESEARCH_SCOPE_MISMATCH')
    state = plan['selected_study_property_state']
    row = next(r for r in data['rows'] if (r['temperature_C'], r['reference_composition_salinity_g_kg'])
               == (state['temperature_C'], state['salinity_g_kg']))
    grouped = {
        'flow_plan': {
            'D': _quantity(plan['nominal_diameter_m'], 'm', 'nominal_diameter'),
            'lift': _quantity(plan['pose']['disc_lift_mm'], 'mm', 'imposed_axial_lift')},
        'property_data': {
            'rho': _quantity(row['density_kg_m3'], 'kg/m3', 'density'),
            'nu': _quantity(row['kinematic_viscosity_m2_s'], 'm2/s', 'kinematic_viscosity'),
            'mu': _quantity(row['dynamic_viscosity_Pa_s'], 'Pa*s', 'dynamic_viscosity'),
            'T': _quantity(row['temperature_C'], 'degC', 'fluid_temperature'),
            'S': _quantity(row['reference_composition_salinity_g_kg'], 'g/kg', 'mass_salinity'),
            'p_abs': _quantity(row['reference_pressure_MPa_absolute'], 'MPa', 'property_reference_absolute_pressure')},
        'legacy_driver': {
            'Q_target': _quantity(driver['Q_M3H'], 'm3/h', 'target_volumetric_flow'),
            'K_limit': _quantity(driver['TOL']['target_kz'], '1', 'research_loss_coefficient_limit')},
    }
    evidence = {}
    for key, quantities in grouped.items():
        pins = locked['r1_sources'] if key == 'property_data' else locked['repository_files']
        evidence[key] = {'identity_status': 'BYTES_VERIFIED', 'sha256': pins[paths[key]],
                         'semantic_status': 'SOURCE_FIELDS_REVIEWED',
                         'model_id': locked['model_id'], 'geometry_revision': locked['geometry_revision'],
                         'study_id': locked['study_id'], 'domain': locked['domain'],
                         'quantities': quantities}
        # The frozen baseline is stricter than the generic assumption calculator.
        # Even assumptions must equal the explicit archived input in this mode.
        for name, quantity in quantities.items():
            supplied = candidate['quantities'][name]
            if any(supplied.get(field) != quantity[field] for field in ('value', 'unit', 'role')):
                raise DataError('BASELINE_SOURCE_FIELD_MISMATCH:' + name)
            if supplied.get('source_id') != key:
                raise DataError('BASELINE_SOURCE_OWNER_MISMATCH:' + name)
    return evidence


def audit_standard_assets(root, overlay, locked):
    manifest_pin = locked['standards_fetch_manifest']
    files, receipt = capture(root, {manifest_pin['path']: manifest_pin['sha256']})
    if not files:
        return {'status': 'MANIFEST_UNAVAILABLE', 'manifest': receipt, 'files': []}
    manifest = parse_json(files[manifest_pin['path']])
    rows = []
    for standard in manifest['standards']:
        for item in standard['files']:
            relative = 'runs/' + standard['source_id'] + '/' + item['filename']
            pins = {relative: item['sha256']}
            _, record = capture(root, pins)
            row = record['files'][0]
            row.update(source_id=standard['source_id'], kind=item['kind'], location='snapshot')
            if row['status'] == 'MISSING' and overlay is not None:
                overlay_relative = standard['source_id'] + '/' + item['filename']
                _, restored = capture(overlay, {overlay_relative: item['sha256']})
                if restored['files'][0]['status'] != 'MISSING':
                    row = dict(restored['files'][0], source_id=standard['source_id'], kind=item['kind'], location='restored_overlay')
                    row['path'] = relative
            if row['status'] == 'VERIFIED' and row['bytes'] != item['bytes']:
                row['status'] = 'SIZE_MISMATCH'
            rows.append(row)
    counts = Counter(row['status'] for row in rows)
    bodies = [row for row in rows if row['kind'] in ('pdf', 'text', 'htm', 'md') and row['status'] == 'VERIFIED']
    return {'status': 'BYTES_COMPLETE_NOT_CLAUSE_REVIEWED' if counts['VERIFIED'] == len(rows) else 'SOURCE_ASSET_HOLD',
            'manifest_sha256': manifest_pin['sha256'], 'registered': len(rows), 'counts': dict(counts),
            'verified_body_or_transcript_files': len(bodies),
            'body_or_transcript_source_count': len({row['source_id'] for row in bodies}),
            'old_has_body_labels_reused_as_current_proof': False, 'clause_review_repeated': False,
            'files': rows}


def audit_standards(root):
    adapter_path = ROOT / 'framework/standards/standards_adapter.py'
    spec = importlib.util.spec_from_file_location('_data_reload_standards_adapter', adapter_path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    if root is None:
        raise DataError('STANDARDS_SNAPSHOT_NOT_PROVIDED')
    adapter = module.StandardsAdapter(root)
    records, card = adapter.query(), adapter.assess_acceptance()
    results = records['results']
    return {'status': 'PINNED_RECORDS_LOADED', 'repository': records['repository'], 'commit': records['commit'],
            'lock_sha256': records['manifest_sha256'], 'record_count': records['count'],
            'layers': dict(Counter(r['provenance']['path'].split('/')[1] for r in results)),
            'recorded_evidence_statuses': dict(Counter(r['source_status'] for r in results)),
            'recorded_evidence_grades': dict(Counter(r['source_grade'] for r in results)),
            'formula_input_metadata_status': records['formula_input_metadata_check']['status'],
            'recorded_statuses_are_new_clause_certification': False,
            'upstream_calc_eligible_count': sum(r['upstream_calc_eligibility']['usable'] for r in results),
            'project_applicability': 'UNCONFIRMED', 'engineering_release': False,
            'acceptance_status': card['acceptance']['status'],
            'acceptance_findings': dict(Counter(row['finding'] for row in card['acceptance']['checks'])),
            'pending_numeric_limits_count': len(card['pending_numeric_limits'])}


def audit_data(*, geometry_root=None, r1_root=None, standards_root=None, standards_assets_root=None):
    """Reload independently available sections. Never use historical PASS alone."""
    result = {'schema': 'valve.data_revalidation/v1', 'version': '1.0.0',
              'requested_action': 'reload_data', 'status': 'BLOCKED', 'preflight_pass': False,
              'data_integrity_pass': False, 'core_inputs_verified': False,
              'source_assets_complete': False, 'exit_status': 2, 'engineering_release': False,
              'manufacturing_authorized': False, 'formal_proof': {'status': 'NOT_RUN'},
              'physical_validated': False, 'solver_started': False, 'geometry_rebuilt': False,
              'mutated_case': False, 'source_files_modified': False,
              'actual_dp_Pa': None, 'actual_K': None, 'errors': [], 'holds': []}
    try:
        locked = load_lock()
        result.update(baseline_commit=locked['repository_commit'], data_lock_sha256=LOCK_SHA256,
                      model_id=locked['model_id'], study_id=locked['study_id'])
        repo, result['repository_inputs'] = capture(ROOT, locked['repository_files'])
        geometry, result['geometry_inputs'] = capture(geometry_root, locked['geometry_sources'])
        r1, result['r1_inputs'] = capture(r1_root, locked['r1_sources'])
        for key in ('repository_inputs', 'geometry_inputs', 'r1_inputs'):
            if result[key]['verified'] != result[key]['expected']:
                result['errors'].append('INCOMPLETE_OR_CHANGED:' + key)
        pause_path = locked['paths']['pause_policy']
        if pause_path in repo:
            paused = _literal_assignments(repo[pause_path], {'OPERATOR_PAUSED'})['OPERATOR_PAUSED']
            result['operator_paused'] = paused
            if paused is not True:
                result['errors'].append('FROZEN_PAUSE_POLICY_CHANGED')
        if len(repo) == len(locked['repository_files']) and len(r1) == len(locked['r1_sources']):
            paths = locked['paths']
            plan = parse_json(repo[paths['flow_plan']])
            data = parse_json(r1[paths['property_data']])
            result['property_replay'] = audit_properties(data, plan, locked['r1_sources'][paths['property_code']])
            candidate = parse_json(repo[paths['study_contract']])
            evidence = source_projection(locked, repo, r1, candidate)
            result['formula_contract'] = contract_audit(candidate, source_evidence=evidence)
            contract = result['formula_contract']
            if contract['errors'] or contract['holds'] or not contract['contract_valid']:
                result['errors'].append('FORMULA_CONTRACT_NOT_SOURCE_RECONCILED')
        try:
            result['standards'] = audit_standards(standards_root)
        except (ValueError, OSError, ImportError, RuntimeError) as exc:
            result['standards'] = {'status': 'UNAVAILABLE_OR_REJECTED', 'error_type': type(exc).__name__}
            result['errors'].append('STANDARDS_SNAPSHOT_NOT_AUTHENTICATED')
        result['standard_assets'] = audit_standard_assets(standards_root, standards_assets_root, locked)
        assets = result['standard_assets']
        if assets['status'] != 'BYTES_COMPLETE_NOT_CLAUSE_REVIEWED':
            result['holds'].append('STANDARD_SOURCE_ASSETS_INCOMPLETE')
        if assets['status'] == 'MANIFEST_UNAVAILABLE':
            result['errors'].append('STANDARDS_SOURCE_MANIFEST_NOT_AUTHENTICATED')
        if any(row['status'] not in ('VERIFIED', 'MISSING') for row in assets['files']):
            result['errors'].append('STANDARD_SOURCE_ASSET_IDENTITY_CONFLICT')
    except (DataError, KeyError, TypeError, ValueError, OSError, RuntimeError, StopIteration) as exc:
        result['errors'].append(str(exc) if isinstance(exc, DataError) else 'DATA_RELOAD_REJECTED:' + type(exc).__name__)
    result['holds'] += ['STANDARD_CLAUSE_REVIEW_NOT_REPEATED', 'PROPERTY_PRIMARY_TABLE_REVIEW_NOT_REPEATED',
                        'MINUS_2C_PHASE_UNRESOLVED', 'PROPERTY_PRESSURE_CORRECTION_NOT_IMPLEMENTED',
                        'ENGINEERING_ACCEPTANCE_HOLD', 'LEAN_PROOF_NOT_RUN', 'CAD_AND_CFD_PAUSED']
    result['errors'] = sorted(set(result['errors']))
    result['holds'] = sorted(set(result['holds']))
    result['core_inputs_verified'] = not result['errors']
    result['source_assets_complete'] = result.get('standard_assets', {}).get('status') == 'BYTES_COMPLETE_NOT_CLAUSE_REVIEWED'
    result['data_integrity_pass'] = result['preflight_pass'] = result['core_inputs_verified'] and result['source_assets_complete']
    if result['core_inputs_verified']:
        result['status'] = ('DATA_IDENTITY_VERIFIED_WITH_RESEARCH_HOLDS' if result['source_assets_complete']
                            else 'DATA_RELOADED_WITH_SOURCE_HOLDS')
        result['exit_status'] = 0 if result['source_assets_complete'] else 1
    return result
