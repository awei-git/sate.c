"""Offline structural checks for the G2 signer-role template.

These are regression checks on template shape, an offline run of the signer's
build-record verifier against a fake `aws`, an offline run of the image
buildspec against fake `aws`/`docker`, and a round trip of the attestation
encoding through release_authority. They are not an IAM evaluator, AWS
simulation, effective-permission test or CodeBuild acceptance.
"""
import base64
import copy
import hashlib
import json
import os
import re
import stat
import subprocess
import sys
from pathlib import Path

import pytest
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa

CREATOR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(CREATOR))
from release_authority import TrustPolicy, authorize_release

TEMPLATE = json.loads((CREATOR / 'restricted-g2-signers/template.json').read_text())
TEST, IMAGE, SIGNER = 'mira-release-test', 'mira-release-image', 'mira-trusted-builder'
PROJECTS = {'TestProject': ('MiraReleaseTestRunner', TEST), 'ImageProject': ('MiraReleaseImageBuilder', IMAGE),
            'TrustedBuilderProject': ('MiraTrustedBuilder', SIGNER)}
PRINCIPAL_PARAMS = {'HumanApproverIamUserArn', 'HumanApproverSsoRoleArn', 'ApprovalSigningKeyArn', 'BuildSigningKeyArn',
                    'SourceConnectionArn', 'SourceRepositoryUrl', 'ReviewedTemplateCommit', 'AttestationRepository',
                    'ObserverUserName', 'ArchiveBucketName', 'ApprovedBucketName'}
CONTROL_DENY = {'iam:*', 'sts:*', 'kms:PutKeyPolicy', 'kms:CreateGrant', 'ssm:*', 's3:*'}
SIGNER_CODEBUILD_DENY = {'codebuild:StartBuild', 'codebuild:StartBuildBatch', 'codebuild:RetryBuild',
                         'codebuild:UpdateProject', 'codebuild:CreateWebhook', 'codebuild:ImportSourceCredentials'}
ALG = {'StringEquals': {'kms:SigningAlgorithm': 'RSASSA_PSS_SHA_256'}}
OBSERVER_READ = {'logs:DescribeLogStreams', 'logs:GetLogEvents', 'logs:FilterLogEvents', 'codebuild:BatchGetBuilds',
                 'codebuild:ListBuildsForProject', 'codebuild:BatchGetProjects', 's3:ListBucket', 's3:GetObject'}

ACCOUNT, REGION = '123456789012', 'us-east-1'
BINDINGS = {'AWS::AccountId': ACCOUNT, 'AWS::Region': REGION, 'AWS::Partition': 'aws', 'EcrRepositoryName': 'mira',
            'SourceRepositoryUrl': 'https://github.com/owner/content.git', 'AttestationRepository': 'owner/content',
            'ReviewedTemplateCommit': 'f' * 40, 'DockerfilePath': 'Dockerfile', 'TestCommand': '/bin/bash test.sh',
            'BuildSigningKeyArn': f'arn:aws:kms:{REGION}:{ACCOUNT}:key/11111111-1111-1111-1111-111111111111',
            'BuildImage': 'aws/codebuild/amazonlinux-aarch64-standard:3.0', 'ComputeType': 'BUILD_GENERAL1_SMALL',
            'EnvironmentType': 'ARM_CONTAINER', 'MiraReleaseTestRunner.Arn': f'arn:aws:iam::{ACCOUNT}:role/MiraReleaseTestRunner',
            'MiraReleaseImageBuilder.Arn': f'arn:aws:iam::{ACCOUNT}:role/MiraReleaseImageBuilder'}


def actions_of(s):
    return [s['Action']] if isinstance(s['Action'], str) else s['Action']


def statements(policy):
    return policy['Statement']


def role_policies(t, role):
    props = t['Resources'][role]['Properties']
    boundary = t['Resources'][props['PermissionsBoundary']['Ref']]['Properties']['PolicyDocument']
    return [p['PolicyDocument'] for p in props['Policies']], boundary


def allowed_actions(t, role):
    inline, boundary = role_policies(t, role)
    return {a for policy in inline + [boundary] for s in statements(policy) if s['Effect'] == 'Allow' for a in actions_of(s)}


def kms_refs(policy):
    return {s['Resource']['Ref'] for s in statements(policy)
            if s['Effect'] == 'Allow' and any(a.startswith('kms:') for a in actions_of(s))}


def spec_of(t, logical):
    sub = t['Resources'][logical]['Properties']['Source']['BuildSpec']['Fn::Sub']
    return sub[0] if isinstance(sub, list) else sub


def signer_anchors(t):
    return t['Resources']['TrustedBuilderProject']['Properties']['Source']['BuildSpec']['Fn::Sub'][1]


def validate(t):
    params = t['Parameters']
    for name in PRINCIPAL_PARAMS:
        assert params[name].get('AllowedPattern'), 'pattern required'
    assert not any('Default' in p for p in params.values()), 'no defaults at all'
    assert 'HumanPrincipalKind' not in params, 'identity kind is derived from the typed parameter, never chosen separately'
    user_pattern, sso_pattern = params['HumanApproverIamUserArn']['AllowedPattern'], params['HumanApproverSsoRoleArn']['AllowedPattern']
    assert re.fullmatch(r'\(arn:aws:iam::\[0-9\]\{12\}:user/[^|]*\)\?', user_pattern), 'IAM-user parameter accepts only user ARNs or empty'
    assert ':user/' not in sso_pattern and 'AWSReservedSSO_' in sso_pattern, 'SSO parameter accepts only SSO roles or empty'
    assert not any(':root' in p.get('AllowedPattern', '') for p in params.values())
    assert t['Rules']['DistinctSigningKeys']['Assertions'][0]['Assert'] == {
        'Fn::Not': [{'Fn::Equals': [{'Ref': 'ApprovalSigningKeyArn'}, {'Ref': 'BuildSigningKeyArn'}]}]}
    empty = [{'Fn::Equals': [{'Ref': 'HumanApproverIamUserArn'}, '']}, {'Fn::Equals': [{'Ref': 'HumanApproverSsoRoleArn'}, '']}]
    assert [a['Assert'] for a in t['Rules']['ExactlyOneHumanApprover']['Assertions']] == [
        {'Fn::Or': empty}, {'Fn::Not': [{'Fn::And': empty}]}]
    assert t['Conditions']['ApproverIsIamUser'] == {'Fn::Not': [empty[0]]}

    # Approver: human principal only; the IAM-user branch, and only that branch, uses the user parameter and requires MFA.
    approver = t['Resources']['MiraReleaseApprover']['Properties']
    assert approver['MaxSessionDuration'] == 3600
    (trust,) = approver['AssumeRolePolicyDocument']['Statement']
    cond, user_branch, sso_branch = trust['Fn::If']
    assert cond == 'ApproverIsIamUser'
    assert user_branch['Principal'] == {'AWS': {'Ref': 'HumanApproverIamUserArn'}}
    assert user_branch['Action'] == 'sts:AssumeRole'
    assert user_branch['Condition']['Bool'] == {'aws:MultiFactorAuthPresent': 'true'}
    assert int(user_branch['Condition']['NumericLessThanEquals']['aws:MultiFactorAuthAge']) <= 900
    assert sso_branch['Action'] == 'sts:AssumeRole'
    assert sso_branch['Condition'] == {'ArnEquals': {'aws:PrincipalArn': {'Ref': 'HumanApproverSsoRoleArn'}}}
    assert set(sso_branch['Principal']) == {'AWS'}
    assert 'HumanApproverIamUserArn' not in json.dumps(sso_branch) and 'HumanApproverSsoRoleArn' not in json.dumps(user_branch)
    for policy in role_policies(t, 'MiraReleaseApprover')[0] + [role_policies(t, 'MiraReleaseApprover')[1]]:
        assert kms_refs(policy) == {'ApprovalSigningKeyArn'}
        allowed = [s for s in statements(policy) if s['Effect'] == 'Allow']
        assert {s['Action'] for s in allowed} == {'kms:Sign', 'kms:GetPublicKey'}
        assert all(s['Condition'] == ALG for s in allowed if s['Action'] == 'kms:Sign')

    # Each CodeBuild role is trusted only by its own project; every boundary carries an explicit deny.
    for logical, (role, name) in PROJECTS.items():
        props = t['Resources'][role]['Properties']
        (trust,) = props['AssumeRolePolicyDocument']['Statement']
        assert trust['Principal'] == {'Service': 'codebuild.amazonaws.com'}
        assert trust['Condition']['StringEquals'] == {'aws:SourceAccount': {'Ref': 'AWS::AccountId'}}
        assert trust['Condition']['ArnEquals']['aws:SourceArn']['Fn::Sub'].endswith(':project/' + name)
        denies = [s for s in statements(role_policies(t, role)[1]) if s['Effect'] == 'Deny']
        assert len(denies) == 1 and CONTROL_DENY <= set(denies[0]['Action']) and denies[0]['Resource'] == '*'
        assert not any(a.split(':')[0] in {'iam', 'sts', 'ssm', 's3'} for a in allowed_actions(t, role))
        project = t['Resources'][logical]['Properties']
        assert project['Name'] == name
        assert project['ServiceRole'] == {'Fn::GetAtt': [role, 'Arn']}
        assert not ({'Triggers', 'SecondarySources', 'SecondarySourceVersions', 'SourceVersion', 'VpcConfig'} & set(project))
        assert project['Artifacts'] == {'Type': 'NO_ARTIFACTS'} and project['ConcurrentBuildLimit'] == 1
        assert 'EnvironmentVariables' not in project['Environment']
        assert 'ReportBuildStatus' not in project['Source']
        assert isinstance(project['Source']['BuildSpec'], dict) and set(project['Source']['BuildSpec']) == {'Fn::Sub'}, 'inline buildspec only'
        assert spec_of(t, logical).startswith('version: 0.2\n'), 'buildspec must be inline, never a repository path'
        assert project['LogsConfig']['CloudWatchLogs']['GroupName'] == {'Ref': role + 'Logs'}
        assert t['Resources'][role + 'Logs']['Properties']['LogGroupName'] == '/aws/codebuild/' + name

    # Repository code (tests, Dockerfile) runs only where no KMS action is reachable.
    for role in ('MiraReleaseTestRunner', 'MiraReleaseImageBuilder'):
        assert not any(a.startswith(('kms:', 'codebuild:')) for a in allowed_actions(t, role)), role + ' must not sign'
        assert {'kms:*', 'codebuild:*'} <= set(statements(role_policies(t, role)[1])[-1]['Action'])
    assert allowed_actions(t, 'MiraReleaseTestRunner') <= {'logs:CreateLogStream', 'logs:PutLogEvents', 'codeconnections:UseConnection',
                                                           'codeconnections:GetConnectionToken', 'codestar-connections:UseConnection',
                                                           'codestar-connections:GetConnectionToken', 'codeconnections:GetConnection',
                                                           'codestar-connections:GetConnection'}, 'test runner may only use the source connection'
    for logical in ('TestProject', 'ImageProject'):
        src = t['Resources'][logical]['Properties']['Source']
        assert src['Type'] == 'GITHUB' and src['Location'] == {'Ref': 'SourceRepositoryUrl'}
        spec = spec_of(t, logical)
        assert 'kms' not in spec and 'BuildSigningKeyArn' not in spec and 'ApprovalSigningKeyArn' not in spec
        assert '"$CODEBUILD_RESOLVED_SOURCE_VERSION"' in spec and 'test -z "$(git status --porcelain --ignored)"' in spec
    assert t['Resources']['TestProject']['Properties']['Environment']['PrivilegedMode'] is False
    test_spec, image_spec = spec_of(t, 'TestProject'), spec_of(t, 'ImageProject')
    assert test_spec.rstrip().endswith('${TestCommand}') and test_spec.count('${TestCommand}') == 1
    assert '${TestCommand}' not in image_spec, 'tests never run in the image project'
    assert image_spec.index('git status --porcelain') < image_spec.index('docker build') < image_spec.index('docker push')
    # Regression for an incident: the multi-stage Dockerfile ends with another
    # workload's stage, so a bare `docker build` ships that workload's image
    # for the mira workload (first post-switch tick exited 127). The
    # image project must pin the creator stage, and the signer's anchored copy
    # must carry the identical buildspec.
    assert '--target creator' in image_spec, 'image build must target the creator stage'
    anchored_image_spec = signer_anchors(t)['ImageSpecB64']['Fn::Base64']['Fn::Sub']
    assert '--target creator' in anchored_image_spec, 'signer anchor must match the project buildspec'
    assert '  exported-variables:\n    - IMAGE_TAG\n    - IMAGE_DIGEST\n' in image_spec
    assert 'IMAGE_TAG="$SOURCE_COMMIT-$CODEBUILD_BUILD_NUMBER"' in image_spec

    # Signer: no source, no repository code, reads the two build records, then signs with the build key only.
    signer = t['Resources']['TrustedBuilderProject']['Properties']
    assert signer['Source']['Type'] == 'NO_SOURCE' and set(signer['Source']) == {'Type', 'BuildSpec'}
    assert signer['Environment']['PrivilegedMode'] is False
    for policy in role_policies(t, 'MiraTrustedBuilder')[0] + [role_policies(t, 'MiraTrustedBuilder')[1]]:
        assert kms_refs(policy) == {'BuildSigningKeyArn'}
        for s in statements(policy):
            if s['Effect'] == 'Allow' and 'kms:Sign' in actions_of(s):
                assert s['Condition'] == ALG
            if s['Effect'] == 'Allow' and any(a.startswith('codebuild:') for a in actions_of(s)):
                assert set(actions_of(s)) == {'codebuild:BatchGetBuilds', 'codebuild:BatchGetProjects'}
                assert [r['Fn::Sub'].rsplit('/', 1)[1] for r in s['Resource']] == [TEST, IMAGE]
    assert allowed_actions(t, 'MiraTrustedBuilder') == {'kms:Sign', 'kms:GetPublicKey', 'codebuild:BatchGetBuilds',
                                                        'codebuild:BatchGetProjects', 'ecr:DescribeImages',
                                                        'logs:CreateLogStream', 'logs:PutLogEvents'}
    assert SIGNER_CODEBUILD_DENY <= set(statements(role_policies(t, 'MiraTrustedBuilder')[1])[-1]['Action'])
    spec = spec_of(t, 'TrustedBuilderProject')
    for forbidden in ('${TestCommand}', 'git ', 'docker', 'SourceConnectionArn', 'ApprovalSigningKeyArn'):
        assert forbidden not in spec
    assert "--key-id '${BuildSigningKeyArn}'" in spec and '--signing-algorithm RSASSA_PSS_SHA_256' in spec
    assert spec.index('/usr/bin/env -i PATH=/usr/local/bin:/usr/bin:/bin') < spec.index('python3 -I -c') < spec.index('aws kms sign')
    assert '"$@" aws kms sign' in spec and 'AWS_CONFIG_FILE=/dev/null' in spec
    assert 'set -euo pipefail' in spec[:spec.index('TEST_BUILD_ID')]
    assert "\"$@\" TEST_BUILD_ID=\"$TEST_BUILD_ID\" IMAGE_BUILD_ID=\"$IMAGE_BUILD_ID\" python3 -I -c '" in spec

    # Signer compares each build with the reviewed configuration compiled into its own buildspec (review finding P2),
    # never with the current, mutable project definition. Those anchors must be exactly what the two projects are created with.
    anchors = signer_anchors(t)
    assert set(anchors) == {'TestSpecB64', 'ImageSpecB64', 'EnvironmentType'}
    assert anchors['TestSpecB64'] == {'Fn::Base64': {'Fn::Sub': spec_of(t, 'TestProject')}}
    assert anchors['ImageSpecB64'] == {'Fn::Base64': {'Fn::Sub': spec_of(t, 'ImageProject')}}
    for logical, privileged in (('TestProject', False), ('ImageProject', True)):
        env = t['Resources'][logical]['Properties']['Environment']
        assert env['Type'] == anchors['EnvironmentType'] and env['PrivilegedMode'] is privileged
        assert env['Image'] == {'Ref': 'BuildImage'} and env['ComputeType'] == {'Ref': 'ComputeType'}
    assert ('R={"mira-release-test":("${TestSpecB64}","${MiraReleaseTestRunner.Arn}",False),'
            '"mira-release-image":("${ImageSpecB64}","${MiraReleaseImageBuilder.Arn}",True)}') in spec
    assert 'src={"type":"GITHUB","location":"${SourceRepositoryUrl}","buildspec":base64.b64decode(spec,validate=True).decode()}' in spec
    assert 'env={"type":"${EnvironmentType}","image":"${BuildImage}","computeType":"${ComputeType}","privilegedMode":priv}' in spec
    for check in ('need(reviewed(b,"source",src),"source_overridden")', 'need(reviewed(b,"environment",env),"environment_overridden")',
                  'need(b.get("serviceRole")==role,"role_overridden")'):
        assert check in spec
    assert spec.index('"role_overridden")') < spec.index('"project_drift")'), 'project only cross-checks, after the build is anchored'

    # Nobody in this stack may start or change builds.
    for role in ('MiraReleaseApprover', 'MiraReleaseTestRunner', 'MiraReleaseImageBuilder', 'MiraTrustedBuilder'):
        assert not any(a in {'codebuild:StartBuild', 'codebuild:*'} for a in allowed_actions(t, role))

    # Observer: existing user, read-only, scoped to this pipeline and the two state prefixes.
    observer = t['Resources']['RestrictedReleaseObserverReadOnly']['Properties']
    assert observer['Users'] == [{'Ref': 'ObserverUserName'}] and 'Roles' not in observer and 'Groups' not in observer
    obs = statements(observer['PolicyDocument'])
    assert all(s['Effect'] == 'Allow' for s in obs)
    assert {a for s in obs for a in actions_of(s)} <= OBSERVER_READ
    assert not any('*' in a for s in obs for a in actions_of(s))
    for s in obs:
        resources = s['Resource'] if isinstance(s['Resource'], list) else [s['Resource']]
        assert all(isinstance(r, dict) for r in resources), 'no wildcard resources'
        if 's3:ListBucket' in actions_of(s):
            assert s['Condition']['StringLike']['s3:prefix'] in (['versions/*'], ['approved/*'])
        if 's3:GetObject' in actions_of(s):
            assert [r['Fn::Sub'] for r in resources] == ['arn:${AWS::Partition}:s3:::${ApprovedBucketName}/approved/*']


def test_template_passes():
    validate(TEMPLATE)


def mutate(fn):
    t = copy.deepcopy(TEMPLATE)
    fn(t)
    return t


def _approver_trust(t):
    return t['Resources']['MiraReleaseApprover']['Properties']['AssumeRolePolicyDocument']['Statement'][0]['Fn::If']


def _inline(t, role):
    return t['Resources'][role]['Properties']['Policies'][0]['PolicyDocument']['Statement']


def _spec_sub(logical, old, new):
    def fn(t):
        sub = t['Resources'][logical]['Properties']['Source']['BuildSpec']['Fn::Sub']
        assert old in spec_of(t, logical)
        if isinstance(sub, list):
            sub[0] = sub[0].replace(old, new)
        else:
            t['Resources'][logical]['Properties']['Source']['BuildSpec']['Fn::Sub'] = sub.replace(old, new)
    return fn


def _readd_kind(t):
    # A rejected earlier shape: one ARN parameter plus an independently chosen kind (review finding P2).
    t['Parameters']['HumanPrincipalKind'] = {'Type': 'String', 'AllowedValues': ['iam-user-mfa', 'identity-center']}


def _user_pattern_accepts_sso(t):
    p = t['Parameters']
    p['HumanApproverIamUserArn']['AllowedPattern'] = p['HumanApproverIamUserArn']['AllowedPattern'][:-2] + '|' + p['HumanApproverSsoRoleArn']['AllowedPattern'][1:]


MUTATIONS = {
    'default_principal': lambda t: t['Parameters']['HumanApproverIamUserArn'].update(Default='arn:aws:iam::123456789012:user/x'),
    'distinct_keys_rule_removed': lambda t: t['Rules'].pop('DistinctSigningKeys'),
    'exactly_one_approver_rule_removed': lambda t: t['Rules'].pop('ExactlyOneHumanApprover'),
    'both_approvers_allowed': lambda t: t['Rules']['ExactlyOneHumanApprover']['Assertions'].pop(0),
    'kind_chosen_independently': _readd_kind,
    'user_param_accepts_sso_role': _user_pattern_accepts_sso,
    'sso_branch_uses_user_param': lambda t: _approver_trust(t)[2]['Condition']['ArnEquals'].update({'aws:PrincipalArn': {'Ref': 'HumanApproverIamUserArn'}}),
    'approver_mfa_removed': lambda t: _approver_trust(t)[1]['Condition'].pop('Bool'),
    'approver_mfa_age_long': lambda t: _approver_trust(t)[1]['Condition']['NumericLessThanEquals'].update({'aws:MultiFactorAuthAge': '86400'}),
    'approver_sso_condition_removed': lambda t: _approver_trust(t)[2].pop('Condition'),
    'approver_session_long': lambda t: t['Resources']['MiraReleaseApprover']['Properties'].update(MaxSessionDuration=43200),
    'approver_signs_build_key': lambda t: _inline(t, 'MiraReleaseApprover')[0].update(Resource={'Ref': 'BuildSigningKeyArn'}),
    'signer_signs_approval_key': lambda t: _inline(t, 'MiraTrustedBuilder')[0].update(Resource={'Ref': 'ApprovalSigningKeyArn'}),
    'signer_algorithm_unrestricted': lambda t: _inline(t, 'MiraTrustedBuilder')[0].pop('Condition'),
    'signer_assumes_roles': lambda t: _inline(t, 'MiraTrustedBuilder').append({'Effect': 'Allow', 'Action': 'sts:AssumeRole', 'Resource': '*'}),
    'signer_trust_any_project': lambda t: t['Resources']['MiraTrustedBuilder']['Properties']['AssumeRolePolicyDocument']['Statement'][0]['Condition'].pop('ArnEquals'),
    'signer_trust_github_oidc': lambda t: t['Resources']['MiraTrustedBuilder']['Properties']['AssumeRolePolicyDocument']['Statement'][0].update(Principal={'Federated': 'token.actions.githubusercontent.com'}),
    'signer_boundary_deny_dropped': lambda t: t['Resources']['MiraTrustedBuilderBoundary']['Properties']['PolicyDocument']['Statement'].pop(),
    'signer_may_start_builds': lambda t: _inline(t, 'MiraTrustedBuilder').append({'Effect': 'Allow', 'Action': 'codebuild:StartBuild', 'Resource': '*'}),
    'signer_has_source': lambda t: t['Resources']['TrustedBuilderProject']['Properties']['Source'].update(Type='GITHUB', Location={'Ref': 'SourceRepositoryUrl'}),
    'signer_privileged': lambda t: t['Resources']['TrustedBuilderProject']['Properties']['Environment'].update(PrivilegedMode=True),
    'signer_runs_tests': _spec_sub('TrustedBuilderProject', 'WORK="$(mktemp -d)"\n', 'WORK="$(mktemp -d)"\n        ${TestCommand}\n'),
    'signer_keeps_caller_env': _spec_sub('TrustedBuilderProject', '/usr/bin/env -i PATH=/usr/local/bin:/usr/bin:/bin ', '/usr/bin/env '),
    'signer_wrong_algorithm': _spec_sub('TrustedBuilderProject', '--signing-algorithm RSASSA_PSS_SHA_256', '--signing-algorithm RSASSA_PKCS1_V1_5_SHA_256'),
    # Review finding P1, first counterexample: repository test code can reach the build key.
    'test_runner_can_sign': lambda t: _inline(t, 'MiraReleaseTestRunner').append({'Effect': 'Allow', 'Action': 'kms:Sign', 'Resource': {'Ref': 'BuildSigningKeyArn'}}),
    'test_runner_kms_deny_dropped': lambda t: statements(t['Resources']['MiraReleaseTestRunnerBoundary']['Properties']['PolicyDocument'])[-1]['Action'].remove('kms:*'),
    'tests_in_signing_project': _spec_sub('TrustedBuilderProject', 'set -euo pipefail\n', 'set -euo pipefail\n        ${TestCommand}\n'),
    'image_builder_can_sign': lambda t: _inline(t, 'MiraReleaseImageBuilder').append({'Effect': 'Allow', 'Action': 'kms:Sign', 'Resource': {'Ref': 'BuildSigningKeyArn'}}),
    # Review finding P1, second counterexample: repository code runs before the image is built from the tree.
    'tests_in_image_project': _spec_sub('ImageProject', 'REGISTRY=', '${TestCommand}\n        REGISTRY='),
    'image_dirty_tree_allowed': _spec_sub('ImageProject', '        test -z "$(git status --porcelain --ignored)"\n', ''),
    'image_tag_reusable': _spec_sub('ImageProject', 'IMAGE_TAG="$SOURCE_COMMIT-$CODEBUILD_BUILD_NUMBER"', 'IMAGE_TAG="$SOURCE_COMMIT"'),
    'test_runner_privileged': lambda t: t['Resources']['TestProject']['Properties']['Environment'].update(PrivilegedMode=True),
    'caller_source_commit': _spec_sub('TestProject', '"$CODEBUILD_RESOLVED_SOURCE_VERSION"', '"$SOURCE_VERSION_INPUT"'),
    'webhook_trigger': lambda t: t['Resources']['ImageProject']['Properties'].update(Triggers={'Webhook': True}),
    'buildspec_from_repo': lambda t: t['Resources']['TestProject']['Properties']['Source'].update(BuildSpec='buildspec.yml'),
    'env_vars_overridable': lambda t: t['Resources']['TrustedBuilderProject']['Properties']['Environment'].update(EnvironmentVariables=[{'Name': 'X', 'Value': 'y'}]),
    'observer_can_write': lambda t: statements(t['Resources']['RestrictedReleaseObserverReadOnly']['Properties']['PolicyDocument'])[-1].update(Action=['s3:GetObject', 's3:PutObject']),
    'observer_can_sign': lambda t: statements(t['Resources']['RestrictedReleaseObserverReadOnly']['Properties']['PolicyDocument']).append({'Effect': 'Allow', 'Action': 'kms:Sign', 'Resource': {'Ref': 'BuildSigningKeyArn'}}),
    'observer_reads_archive_objects': lambda t: statements(t['Resources']['RestrictedReleaseObserverReadOnly']['Properties']['PolicyDocument']).append({'Effect': 'Allow', 'Action': 's3:GetObject', 'Resource': {'Fn::Sub': 'arn:${AWS::Partition}:s3:::${ArchiveBucketName}/versions/*'}}),
    # Review finding P2: the signer's reference must be the reviewed configuration, not the current project.
    'signer_trusts_current_project_role': _spec_sub('TrustedBuilderProject', 'need(b.get("serviceRole")==role,', 'need(b.get("serviceRole")==p.get("serviceRole"),'),
    'signer_trusts_current_project_source': _spec_sub('TrustedBuilderProject', 'need(reviewed(b,"source",src),', 'need(reviewed(b,"source",p["source"]),'),
    'anchor_test_spec_stale': _spec_sub('TestProject', '${TestCommand}\n', 'true\n'),
    'anchor_image_spec_stale': _spec_sub('ImageProject', "docker build --pull", "docker build"),
    'anchor_roles_swapped': _spec_sub('TrustedBuilderProject', '("${TestSpecB64}","${MiraReleaseTestRunner.Arn}"', '("${TestSpecB64}","${MiraReleaseImageBuilder.Arn}"'),
    'anchor_privilege_flipped': _spec_sub('TrustedBuilderProject', '"${MiraReleaseImageBuilder.Arn}",True)', '"${MiraReleaseImageBuilder.Arn}",False)'),
    'project_image_not_parameter': lambda t: t['Resources']['ImageProject']['Properties']['Environment'].update(Image='unreviewed/image:new'),
    'anchor_env_type_fixed': lambda t: signer_anchors(t).update(EnvironmentType='LINUX_CONTAINER'),
    'observer_any_prefix': lambda t: statements(t['Resources']['RestrictedReleaseObserverReadOnly']['Properties']['PolicyDocument'])[2].pop('Condition'),
}


@pytest.mark.parametrize('name', sorted(MUTATIONS))
def test_mutation_rejected(name):
    t = mutate(MUTATIONS[name])
    assert t != TEMPLATE, 'mutation must change the template'
    with pytest.raises((AssertionError, KeyError, ValueError, TypeError)):
        validate(t)


@pytest.mark.parametrize('param,value,ok', [
    ('HumanApproverIamUserArn', 'arn:aws:iam::123456789012:user/ReviewHuman', True),
    ('HumanApproverIamUserArn', '', True),
    ('HumanApproverIamUserArn', 'arn:aws:iam::123456789012:role/aws-reserved/sso.amazonaws.com/AWSReservedSSO_Approve_0123456789abcdef', False),
    ('HumanApproverIamUserArn', 'arn:aws:iam::123456789012:root', False),
    ('HumanApproverSsoRoleArn', 'arn:aws:iam::123456789012:role/aws-reserved/sso.amazonaws.com/AWSReservedSSO_Approve_0123456789abcdef', True),
    ('HumanApproverSsoRoleArn', '', True),
    ('HumanApproverSsoRoleArn', 'arn:aws:iam::123456789012:user/ReviewHuman', False),
    ('HumanApproverSsoRoleArn', 'arn:aws:iam::123456789012:role/MiraContentHost', False),
])
def test_approver_parameter_types_cannot_be_crossed(param, value, ok):
    # CloudFormation matches AllowedPattern against the whole value; the mismatched pair from review must not validate.
    assert (re.fullmatch(TEMPLATE['Parameters'][param]['AllowedPattern'], value) is not None) is ok


def _render(text):
    return re.sub(r'\$\{([A-Za-z0-9:.]+)\}', lambda m: BINDINGS[m.group(1)], text)


for _key, _logical in (('TestSpecB64', 'TestProject'), ('ImageSpecB64', 'ImageProject')):
    BINDINGS[_key] = base64.b64encode(_render(spec_of(TEMPLATE, _logical)).encode()).decode()


def _commands(logical):
    spec = _render(spec_of(TEMPLATE, logical))
    body = spec.split('      - |\n', 1)[1]
    return '\n'.join(line[8:] for line in body.split('\n'))


def _snippets():
    spec = spec_of(TEMPLATE, 'TrustedBuilderProject')
    found = re.findall(r"python3 -I -c '([^']*)' > (\w+\.json)", spec)
    assert [f for _, f in found] == ['payload.json', 'attestation.json']
    return [re.sub(r'\n {8}', '\n', _render(code)) for code, _ in found]


def _run(code, cwd, env):
    return subprocess.run([sys.executable, '-I', '-c', code], cwd=cwd, env=env, check=True, capture_output=True).stdout


def _fake_bin(tmp_path, responses):
    """Fake `aws` that answers from a fixture and logs every call; `docker` that only logs."""
    bin_dir = tmp_path / 'bin'
    bin_dir.mkdir(exist_ok=True)
    (tmp_path / 'responses.json').write_text(json.dumps(responses))
    script = (f'#!{sys.executable}\nimport json,sys\nargs=sys.argv[1:]\n'
              f'open({str(tmp_path / "calls.log")!r},"a").write(" ".join(["aws"]+args)+"\\n")\n'
              f'r=json.load(open({str(tmp_path / "responses.json")!r}))\n'
              'key=" ".join(args[:2])\n'
              'if key not in r: sys.exit(254)\n'
              'v=r[key]\nsys.stdout.write(v if isinstance(v,str) else json.dumps(v))\n')
    (bin_dir / 'aws').write_text(script)
    (bin_dir / 'docker').write_text(f'#!/bin/sh\necho "docker $*" >> {tmp_path / "calls.log"}\n'
                                    '[ "$1" != login ] || cat > /dev/null\n')
    for f in bin_dir.iterdir():
        f.chmod(f.stat().st_mode | stat.S_IEXEC)
    return bin_dir


COMMIT = 'a' * 40
DIGEST = 'sha256:' + 'b' * 64
TEST_ID, IMAGE_ID = TEST + ':' + '1' * 8 + '-1111-4111-8111-' + '1' * 12, IMAGE + ':' + '2' * 8 + '-2222-4222-8222-' + '2' * 12


def _project(name, spec):
    return {'name': name, 'arn': f'arn:aws:codebuild:{REGION}:{ACCOUNT}:project/{name}',
            'serviceRole': BINDINGS['MiraReleaseTestRunner.Arn' if name == TEST else 'MiraReleaseImageBuilder.Arn'],
            'source': {'type': 'GITHUB', 'location': BINDINGS['SourceRepositoryUrl'], 'buildspec': spec},
            'environment': {'type': 'ARM_CONTAINER', 'image': 'aws/codebuild/amazonlinux-aarch64-standard:3.0',
                            'computeType': 'BUILD_GENERAL1_SMALL', 'privilegedMode': name == IMAGE, 'environmentVariables': []}}


def _records():
    projects = [_project(TEST, _render(spec_of(TEMPLATE, 'TestProject'))), _project(IMAGE, _render(spec_of(TEMPLATE, 'ImageProject')))]
    builds = []
    for bid, p, number in ((TEST_ID, projects[0], 7), (IMAGE_ID, projects[1], 9)):
        builds.append({'id': bid, 'projectName': p['name'], 'buildStatus': 'SUCCEEDED', 'buildComplete': True,
                       'buildNumber': number, 'resolvedSourceVersion': COMMIT, 'serviceRole': p['serviceRole'],
                       'source': copy.deepcopy(p['source']), 'environment': copy.deepcopy(p['environment'])})
    builds[1]['exportedEnvironmentVariables'] = [{'name': 'IMAGE_TAG', 'value': COMMIT + '-9'}, {'name': 'IMAGE_DIGEST', 'value': DIGEST}]
    images = {'imageDetails': [{'imageDigest': DIGEST, 'imageTags': [COMMIT + '-9'], 'registryId': ACCOUNT}]}
    return builds, projects, images


def _verify(tmp_path, change=None):
    builds, projects, images = _records()
    if change:
        change(builds, projects, images)
    bin_dir = _fake_bin(tmp_path, {'codebuild batch-get-builds': {'builds': builds},
                                   'codebuild batch-get-projects': {'projects': projects},
                                   'ecr describe-images': images})
    env = {'PATH': f'{bin_dir}:/usr/bin:/bin', 'TEST_BUILD_ID': TEST_ID, 'IMAGE_BUILD_ID': IMAGE_ID}
    return subprocess.run([sys.executable, '-I', '-c', _snippets()[0]], cwd=tmp_path, env=env, capture_output=True, text=True)


def test_signer_verifier_accepts_bound_builds(tmp_path):
    result = _verify(tmp_path)
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout) == {'schema': 1, 'source_commit': COMMIT, 'image_digest': DIGEST, 'tests_passed': True,
                                         'repository': 'owner/content', 'builder_workflow_commit': 'f' * 40}
    calls = (tmp_path / 'calls.log').read_text()
    assert f'--image-ids imageDigest={DIGEST}' in calls and f'--registry-id {ACCOUNT}' in calls and 'kms' not in calls


def _set(i, path, value):
    def change(builds, projects, images):
        target = builds[i]
        for key in path[:-1]:
            target = target[key]
        target[path[-1]] = value
    return change


def _both(i, path, value):
    # Project maintenance or drift: the project and the build it ran change together, so they still agree with each other.
    def change(builds, projects, images):
        for target in (builds[i], projects[i]):
            for key in path[:-1]:
                target = target[key]
            target[path[-1]] = value
    return change


def _project_only(i, path, value):
    def change(builds, projects, images):
        target = projects[i]
        for key in path[:-1]:
            target = target[key]
        target[path[-1]] = value
    return change


NOOP_SPEC = 'version: 0.2\nphases:\n  build:\n    commands:\n      - true\n'

VERIFIER_REJECTIONS = {
    # Review finding P2: the counterexamples that an earlier verifier accepted.
    'joint_noop_test_buildspec': (_both(0, ['source', 'buildspec'], NOOP_SPEC), 'source_overridden'),
    'joint_unreviewed_image': (_both(1, ['environment', 'image'], 'unreviewed/image:new'), 'environment_overridden'),
    'joint_other_test_role': (_both(0, ['serviceRole'], f'arn:aws:iam::{ACCOUNT}:role/Other'), 'role_overridden'),
    'joint_compute_changed': (_both(1, ['environment', 'computeType'], 'BUILD_GENERAL1_LARGE'), 'environment_overridden'),
    'joint_image_unprivileged': (_both(1, ['environment', 'privilegedMode'], False), 'environment_overridden'),
    'joint_source_type_changed': (_both(0, ['source', 'type'], 'S3'), 'source_overridden'),
    # Build still matches the reviewed configuration, but the project no longer does: refuse and surface the drift.
    'project_drift_buildspec': (_project_only(0, ['source', 'buildspec'], NOOP_SPEC), 'project_drift'),
    'project_drift_role': (_project_only(1, ['serviceRole'], f'arn:aws:iam::{ACCOUNT}:role/Other'), 'project_drift'),
    'project_drift_env_vars': (_project_only(0, ['environment', 'environmentVariables'], [{'name': 'X', 'value': 'y'}]), 'project_drift'),

    'tests_failed': (_set(0, ['buildStatus'], 'FAILED'), 'build_not_succeeded'),
    'image_build_in_progress': (_set(1, ['buildComplete'], False), 'build_not_succeeded'),
    'tests_on_other_commit': (_set(0, ['resolvedSourceVersion'], 'c' * 40), 'tests_and_image_commit_differ'),
    'unresolved_commit': (_set(1, ['resolvedSourceVersion'], 'main'), 'unresolved_source_commit'),
    'buildspec_override_on_tests': (_set(0, ['source', 'buildspec'], 'version: 0.2\nphases: {build: {commands: [true]}}'), 'source_overridden'),
    'other_repository': (_set(1, ['source', 'location'], 'https://github.com/evil/content.git'), 'wrong_repository'),
    'environment_override': (_set(0, ['environment', 'environmentVariables'], [{'name': 'X', 'value': 'y', 'type': 'PLAINTEXT'}]), 'environment_overridden'),
    'image_override': (_set(1, ['environment', 'image'], 'evil/image:latest'), 'environment_overridden'),
    'service_role_override': (_set(1, ['serviceRole'], f'arn:aws:iam::{ACCOUNT}:role/Other'), 'role_overridden'),
    'secondary_source': (_set(1, ['secondarySources'], [{'type': 'S3'}]), 'secondary_source'),
    'digest_not_exported': (_set(1, ['exportedEnvironmentVariables'], []), 'image_binding'),
    'tag_from_other_build': (_set(1, ['buildNumber'], 10), 'image_binding'),
    'build_swapped_projects': (_set(0, ['projectName'], IMAGE), 'build_not_succeeded'),
    'image_missing_from_repository': (lambda b, p, i: i.update(imageDetails=[]), 'image_not_in_repository'),
    'repository_tag_moved': (lambda b, p, i: i['imageDetails'][0].update(imageTags=['latest']), 'image_not_in_repository'),
    'project_from_other_account': (lambda b, p, i: p[0].update(arn=f'arn:aws:codebuild:{REGION}:999999999999:project/{TEST}'), 'wrong_project'),
}


@pytest.mark.parametrize('name', sorted(VERIFIER_REJECTIONS))
def test_signer_verifier_refuses(tmp_path, name):
    change, code = VERIFIER_REJECTIONS[name]
    result = _verify(tmp_path, change)
    assert result.returncode != 0 and result.stdout == ''
    assert code in result.stderr


def _git(cwd, *args):
    subprocess.run(['git', '-c', 'user.email=test', '-c', 'user.name=t', *args], cwd=cwd, check=True, capture_output=True)


def _image_build(tmp_path, dirty):
    repo = tmp_path / 'src'
    repo.mkdir()
    _git(repo, 'init', '-q')
    (repo / 'Dockerfile').write_text('FROM scratch\n')
    (repo / 'app.txt').write_text('reviewed\n')
    _git(repo, 'add', '.')
    _git(repo, 'commit', '-qm', 'reviewed')
    commit = subprocess.run(['git', 'rev-parse', 'HEAD'], cwd=repo, check=True, capture_output=True, text=True).stdout.strip()
    if dirty:
        (repo / 'app.txt').write_text('changed after checkout\n')
    bin_dir = _fake_bin(tmp_path, {'ecr get-login-password': 'token', 'ecr describe-images': DIGEST})
    script = _commands('ImageProject') + '\nprintf "%s %s" "$IMAGE_TAG" "$IMAGE_DIGEST"\n'
    env = {'PATH': f'{bin_dir}:/usr/bin:/bin', 'CODEBUILD_RESOLVED_SOURCE_VERSION': commit, 'CODEBUILD_BUILD_NUMBER': '9'}
    result = subprocess.run(['bash', '-c', script], cwd=repo, env=env, stdin=subprocess.DEVNULL, capture_output=True, text=True)
    calls = (tmp_path / 'calls.log').read_text() if (tmp_path / 'calls.log').exists() else ''
    return result, commit, calls


def test_image_buildspec_builds_clean_checkout_and_exports_binding(tmp_path):
    result, commit, calls = _image_build(tmp_path, dirty=False)
    assert result.returncode == 0, result.stderr
    assert result.stdout == f'{commit}-9 {DIGEST}'
    assert 'docker build --pull --target creator -f Dockerfile' in calls and 'docker push' in calls and 'kms' not in calls


def test_image_buildspec_refuses_modified_tree_before_docker(tmp_path):
    result, _, calls = _image_build(tmp_path, dirty=True)
    assert result.returncode != 0
    assert 'docker' not in calls and 'kms' not in calls


def _pack(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':')).encode()


def _attest(tmp_path, key, change=None):
    result = _verify(tmp_path, change)
    assert result.returncode == 0, result.stderr
    payload = result.stdout.encode()
    (tmp_path / 'payload.json').write_bytes(payload)
    # Stand-in for `aws kms sign ... RSASSA_PSS_SHA_256` (digest-sized salt, base64 text output).
    signature = key.sign(payload, padding.PSS(mgf=padding.MGF1(hashes.SHA256()), salt_length=32), hashes.SHA256())
    (tmp_path / 'signature.b64').write_text(base64.b64encode(signature).decode() + '\n')
    return _run(_snippets()[1], tmp_path, {'PATH': os.environ.get('PATH', '')})


def _authorize(approver, builder, attestation, workflow='f' * 40):
    public = [k.public_key().public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo)
              for k in (approver, builder)]
    policy = TrustPolicy(public[0], public[1], 'test-account/test-host', 'owner/content', workflow)
    execution = '11111111-1111-4111-8111-111111111111'
    candidate = _pack(dict(schema=1, execution_id=execution, operation='activate', workload='mira',
                           source_commit=COMMIT, image_digest=DIGEST, rollback_image_digest='sha256:' + 'c' * 64,
                           test_attestation_digest=hashlib.sha256(attestation).hexdigest(), config_digest='e' * 64))
    digest = hashlib.sha256(candidate).hexdigest()
    approval_payload = _pack(dict(schema=1, execution_id=execution, candidate_digest=digest, audience=policy.audience,
                                  issued_at=100, expires_at=200))
    approval_sig = approver.sign(approval_payload, padding.PSS(mgf=padding.MGF1(hashes.SHA256()), salt_length=32), hashes.SHA256())
    approval = _pack({'payload': base64.b64encode(approval_payload).decode(), 'signature': base64.b64encode(approval_sig).decode()})
    return authorize_release(candidate, approval, attestation, execution_id=execution, expected_digest=digest, policy=policy, now=150)


@pytest.fixture(scope='module')
def keys():
    return [rsa.generate_private_key(public_exponent=65537, key_size=3072) for _ in range(2)]


def test_signer_attestation_round_trips_through_release_authority(tmp_path, keys):
    approver, builder = keys
    result = _authorize(approver, builder, _attest(tmp_path, builder))
    assert result.candidate.fields['image_digest'] == DIGEST


def test_signer_attestation_signed_by_approval_key_rejected(tmp_path, keys):
    approver, builder = keys
    with pytest.raises(Exception):
        _authorize(approver, builder, _attest(tmp_path, approver))


def test_signer_attestation_wrong_workflow_commit_rejected(tmp_path, keys):
    approver, builder = keys
    with pytest.raises(ValueError, match='unreviewed_or_untested_release'):
        _authorize(approver, builder, _attest(tmp_path, builder), workflow='0' * 40)
