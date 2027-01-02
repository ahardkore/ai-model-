"""Transport-level dashboard validation; domain/path checks remain in their owners."""
import math
import re
from dashboard_coding import CODING_ACTIONS
from dashboard_applications import APPLICATION_ACTIONS
from dashboard_research import RESEARCH_ACTIONS
from dashboard_skills import SKILL_ACTIONS
from dashboard_system import SYSTEM_ACTIONS
from dashboard_icm import ICM_ACTIONS


class RequestValidationError(ValueError):
    def __init__(self, field, message):
        self.field = field
        super().__init__(message)


ACTIONS = CODING_ACTIONS | APPLICATION_ACTIONS | RESEARCH_ACTIONS | SKILL_ACTIONS | SYSTEM_ACTIONS | ICM_ACTIONS | frozenset({
    'ask', 'listen', 'history', 'historyPage', 'clear', 'releaseModel', 'writePassage',
    'setupChatModel', 'setupLamqModel', 'chatModelJob', 'cancelChatModelJob',
    'analysisJob', 'cancelAnalysisJob', 'evaluationJob', 'cancelEvaluationJob',
    'bookJob', 'cancelBookJob', 'project', 'saveEntry', 'removeEntry', 'addTask',
    'toggleTask', 'removeTurn', 'backup', 'restore', 'installPack', 'removePack', 'installAllPacks',
    'due', 'evaluate', 'compare', 'embedLibrary', 'index', 'readingExamples',
    'pauseAutonomy', 'resumeAutonomy', 'directAutonomy', 'enrollWorker', 'checkWorkers', 'scanWorkers', 'userActivity', 'saveAutonomySettings', 'saveUserSettings',
    'saveChatRouting', 'chatRoutingProgress', 'markInboxRead', 'createBackup', 'restoreBackup',
    'addSelfCommitment', 'consolidateSelf', 'applySelfRepair', 'goalDisposition', 'setSubconsciousModel',
    'feedback', 'train', 'stop', 'resume', 'profile', 'wakeWord',
})
MODEL_ACTIONS = frozenset({'researchTask','appResearchBuild','researchAssess','appReview','appPlan','appChange','appGenerate','appRepair','ask', 'listen', 'writePassage', 'codeDraft', 'codeDraftBatch', 'codeImprove', 'codeExplain','skillSuggest'})
_REQUIRED = {
    'researchSearch': ('query',), 'researchBrowser': ('url',), 'researchTask': ('question','model'),
    'appResearchBuild': ('application','revision','question','model'),
    'researchCollect': ('question','sources'), 'researchRead': ('research',), 'researchAssess': ('research','model'),
    'appAttachResearch': ('application','research_ids'),
    'appReview': ('application','model'), 'appQuality': ('application',),
    'appPlan': ('model','kind','description'), 'appChange': ('model','application','revision','instruction','paths'),
    'appCreate': ('kind','description'), 'appGenerate': ('application','model'),
    'appRepair': ('application','model'), 'appRestore': ('application','revision','current_revision'), 'appSave': ('application','revision','files'),
    **{action:('application',) for action in ('appOpen','appScaffold','appTest','appExport','appHistory')},
    'appInspect': ('application','path'),
    'directAutonomy': ('instruction',),
    'skillReview': ('skill','decision'), 'skillSuggest': ('model',),
    'ask': ('text', 'model', 'profile'), 'listen': ('model', 'profile'),
    'writePassage': ('model', 'instruction', 'notes', 'excerpt'),
    'setupChatModel': ('model_size',), 'setupLamqModel': ('lamq_model',), 'evaluate': ('version',),
    'index': ('name', 'content'), 'profile': ('name', 'content'),
    'codeRead': ('path',), 'codeInspect': ('path',),
    'codeDraft': ('path', 'model', 'request'),
    'codeDraftBatch': ('model', 'request', 'paths'),
    'codeExplain': ('model', 'report'), 'codeImprove': ('model', 'proposal', 'feedback'),
    'codeApply': ('proposal',), 'codeDiscard': ('proposal',),
    'codeRevise': ('proposal', 'content'), 'codeRea': ('operation',), 'codeCommand': ('command',),
    'reaAcknowledge': ('acknowledge',), 'reaAdminister': ('enabled',),
    'reaMcpCall': ('tool',),
    'downloadQuarantine': ('url',),
    'pdfWrite': ('name', 'text'),
    'chartWrite': ('name', 'text'), 'docxWrite': ('name', 'text'),
    'xlsxWrite': ('name', 'text'), 'epubWrite': ('name', 'text'),
    'pptxWrite': ('name', 'text'), 'odtWrite': ('name', 'text'), 'notebookWrite': ('name', 'text'),
    'docWrite': ('name', 'text'), 'mdWrite': ('name', 'text'), 'pngWrite': ('name', 'text'), 'wavWrite': ('name', 'text'),
    'convertWrite': ('name', 'text', 'target'), 'buildWrite': ('name', 'text'), 'templateWrite': ('name', 'text'),
    'exploitPoc': ('name', 'text'), 'replicaWrite': ('name', 'target'),
    'hostModWrite': ('name', 'text', 'kind'), 'persistWrite': ('name', 'text', 'kind'),
    'credential': ('operation',), 'mail': ('operation', 'host', 'credential_name', 'passphrase', 'username'),
    'cognitionAnalyze': ('tool', 'text'), 'wakeWord': ('on',),
    'toolRevoke': ('tool',),
    'saveEntry': ('table', 'title', 'body'), 'removeEntry': ('table', 'title'),
    'addTask': ('body',), 'toggleTask': ('id',), 'removeTurn': ('id',),
    'restore': ('data',), 'installPack': ('slug',), 'removePack': ('slug',),
    'compare': ('names', 'reference'), 'train': ('steps', 'width', 'heads', 'layers', 'context', 'merges'),
    'resume': ('steps',), 'saveChatRouting': ('settings',), 'saveUserSettings': ('settings',),
    'icmRead': ('path',), 'icmEdit': ('path', 'content'),
    'icmWorkspaceBuild': ('name',), 'icmWorkspaceStatus': ('name',),
    'icmWorkspaceCheck': ('name', 'verdict'), 'icmWorkspaceArchive': ('name',),
    'icmWorkspaceBrief': ('name',), 'icmWorkspaceSave': ('name', 'content'),
    'icmWorkspaceAudit': ('name',), 'icmQuotes': ('name',), 'icmViz': ('name',),
    'icmWrite': ('path', 'content'), 'icmVerify': (), 'icmIngest': (),
}
_STRINGS = frozenset({'url','research','current_revision','application','kind','description','revision','text', 'model', 'profile', 'instruction', 'notes', 'excerpt',
    'model_size', 'lamq_model', 'version', 'name', 'content', 'path', 'request', 'question',
    'proposal', 'feedback', 'table', 'title', 'body', 'due', 'slug', 'reference',
    'query', 'encoding', 'parent', 'validation', 'job', 'routing_id','skill','decision','operation','tool',
    'provider','address','target','destination','other','command','values','verdict','detail',
    'credential_name','secret','passphrase','new_passphrase','username','sender','subject','mailbox','recipients','host','form'})
_INTS = frozenset({'max_bytes', 'timeout', 'steps', 'width', 'heads', 'layers', 'context', 'merges', 'kv',
    'eval_every', 'patience', 'validation_tokens', 'checkpoint_every', 'id', 'sample_rate', 'port', 'ttl_days', 'limit'})
_BOOLS = frozenset({'local','speak', 'modern', 'rope', 'semantic', 'strings', 'source', 'acknowledge', 'refresh', 'enabled', 'dry_run'})


def validate_session(session):
    if (not isinstance(session, str) or not session.strip() or len(session) > 200
            or any(ord(c) < 32 or 127 <= ord(c) <= 159 for c in session)):
        raise RequestValidationError('session', 'Use a nonempty session name up to 200 characters without control characters.')
    return session  # Identity is preserved; never silently trim/rename a workspace.


def validate_request(req, config=None):
    if not isinstance(req, dict):
        raise RequestValidationError('request', 'Expected a JSON object.')
    action = req.get('action')
    if not isinstance(action, str) or action not in ACTIONS:
        raise RequestValidationError('action', 'Choose a supported action.')
    validate_session(req.get('session'))
    if 'before' in req and (type(req['before']) is not int or not 0 < req['before'] <= 9223372036854775807):
        raise RequestValidationError('before', 'before must be a positive 64-bit turn identifier.')
    required = set(_REQUIRED.get(action, ()))
    if action.endswith('Job'):
        required.add('job')
    for field in sorted(required):
        if field not in req:
            raise RequestValidationError(field, f'Missing required field: {field}.')
    for field, value in req.items():
        if field in _STRINGS and not isinstance(value, str):
            raise RequestValidationError(field, f'{field} must be text.')
        if field in _INTS and type(value) is not int:
            raise RequestValidationError(field, f'{field} must be an integer.')
        if field in _BOOLS and type(value) is not bool:
            raise RequestValidationError(field, f'{field} must be true or false.')
        if field == 'rate' and (type(value) not in (int, float) or not math.isfinite(value)):
            raise RequestValidationError(field, 'rate must be a finite number.')
        if field == 'args':
            if not isinstance(value, list) or len(value) > 64 or not all(isinstance(item, str) and len(item) <= 1000 for item in value):
                raise RequestValidationError(field, 'args must be a list of at most 64 short text arguments.')
        if field in ('paths', 'references', 'names', 'proposals', 'research_ids', 'stages', 'sources'):
            if not isinstance(value, list) or len(value) > 128 or not all(isinstance(item, str) for item in value):
                raise RequestValidationError(field, f'{field} must be a list of names (at most 128).')
        if field in ('data', 'report','files','plan','settings','arguments') and not isinstance(value, dict):
            raise RequestValidationError(field, f'{field} must be an object.')
        if field == 'routing_id' and not re.fullmatch(r'[A-Za-z0-9_-]{1,64}', value):
            raise RequestValidationError(field, 'routing_id must be 1–64 letters, digits, underscores or hyphens.')
    if action == 'ask' and not req['text'].strip():
        raise RequestValidationError('text', 'Enter a message.')
    for field in ('model', 'profile'):
        if field in req and (not req[field].strip() or len(req[field]) > 200):
            raise RequestValidationError(field, f'Choose a valid {field} name.')
    if config is not None and action in MODEL_ACTIONS:
        auto = req['model'] == 'Auto' and action in ('ask', 'listen')
        if not auto and req['model'] != 'Local tools' and req['model'] not in config.get('models', {}):
            raise RequestValidationError('model', 'Choose an available model.')
        if req['model'] == 'Auto' and action not in ('ask', 'listen'):
            raise RequestValidationError('model', 'Auto is for live chat; choose an explicit model for this tool.')
        if action in ('ask', 'listen') and req['profile'] not in config.get('profiles', {}):
            raise RequestValidationError('profile', 'Choose an available profile.')
    return req
