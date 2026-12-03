package com.yuna.launcher.launcher

import android.app.Application
import com.yuna.launcher.di.AppGraph

/**
 * Ilova boshlanishida bitta DI grafi yaratiladi (AppGraph lazy - og'ir
 * kompyuter ishlari birinchi kerak bo'lganda bajariladi).
 */
class YunaApplication : Application() {

    lateinit var graph: AppGraph
        private set

    override fun onCreate() {
        super.onCreate()
        graph = AppGraph(this)
    }
}
