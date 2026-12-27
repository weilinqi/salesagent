// Run in one process: compatible with Node 20+ and restricted desktop sandboxes.
require('./auth.test.cjs')
require('./websocket.test.cjs')

require('./knowledge.test.cjs')
require('./history.test.cjs')
require('./practiceModuleNavigation.test.cjs')
require('./followUpArchiveScope.test.cjs')
require('./pendingReview.test.cjs')
require('./schoolPreparation.test.cjs')
require('./autoPreparation.test.cjs')
require('./dailyBriefs.test.cjs')
require('./backendProxy.test.cjs')

require('./chatMessageIdentity.test.cjs')

require('./suggestionsVisibility.test.cjs')
require('./practiceConsistency.test.cjs')

require('./audioPause.test.cjs')
require('./defaultVoice.test.cjs')
require('./guide.test.cjs')
