local LrPrefs = import 'LrPrefs'
local LrView = import 'LrView'

return {
    sectionsForTopOfDialog = function(f)
        local prefs = LrPrefs.prefsForPlugin()
        if prefs.keepRenders == nil then prefs.keepRenders = true end
        return {
            {
                title = 'With Lightroom Edits',
                bind_to_object = prefs,
                f:checkbox {
                    title = 'Keep TIFFs in Pictures/Pancake Stacker after Pancake quits',
                    value = LrView.bind('keepRenders'),
                },
                f:static_text {
                    title = 'Each export creates a folder. Delete it in Finder when you no longer need it.',
                },
                f:static_text {
                    title = 'Turn this off for temporary TIFFs. Saved projects will lose those sources.',
                },
            },
        }
    end,
}
