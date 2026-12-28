package com.dprokos.tvmedia

import android.app.Activity
import android.content.Context
import android.content.Intent
import android.os.Bundle
import android.text.Editable
import android.text.SpannableString
import android.text.Spanned
import android.text.TextWatcher
import android.text.style.ForegroundColorSpan
import android.view.KeyEvent
import android.view.View
import android.view.ViewGroup
import android.view.inputmethod.EditorInfo
import android.view.inputmethod.InputMethodManager
import android.widget.EditText
import android.widget.ImageView
import android.widget.LinearLayout
import android.widget.TextView

/**
 * Αναζήτηση στο video club, φτιαγμένη για τηλεχειριστήριο: το πληκτρολόγιο ανοίγει μόνο
 * με OK στο πεδίο, οι κατηγορίες είναι κουμπάκια, και πριν το «Δείξε» φαίνεται ζωντανά
 * πόσα βρέθηκαν (με το φόντο του πρώτου). Επιστρέφει [EXTRA_QUERY] και [EXTRA_GENRE].
 */
class SearchActivity : Activity() {
    private lateinit var field: EditText
    private lateinit var chips: FlowLayout
    private lateinit var count: TextView
    private lateinit var note: TextView
    private lateinit var show: TextView
    private lateinit var reset: TextView
    private lateinit var backdrop: ImageView
    private lateinit var catalog: LibraryCatalog
    private var genre = ""
    private var result: SearchResult? = null
    private var touch = false

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        Device.lockListOrientation(this)
        setContentView(R.layout.activity_search)
        touch = Device.isTouch(this)
        catalog = LibraryStore.get(this)
        field = findViewById(R.id.search_field)
        chips = findViewById(R.id.search_chips)
        count = findViewById(R.id.search_count)
        note = findViewById(R.id.search_note)
        show = findViewById(R.id.search_show)
        reset = findViewById(R.id.search_reset)
        backdrop = findViewById(R.id.search_backdrop)

        if (Device.isPhone(this)) compact()
        tintSearchIcon()

        field.hint = getString(if (touch) R.string.library_search_hint else R.string.library_search_hint_tv)
        field.setText(intent.getStringExtra(EXTRA_QUERY).orEmpty())
        field.setSelection(field.text.length)
        genre = intent.getStringExtra(EXTRA_GENRE).orEmpty()

        if (!touch) {
            // TV: η εστίαση στο πεδίο δεν ανοίγει πληκτρολόγιο· το OK το ανοίγει.
            field.showSoftInputOnFocus = false
            field.setOnClickListener { openKeyboard() }
        }
        field.setOnEditorActionListener { _, action, event ->
            val enter = event?.keyCode == KeyEvent.KEYCODE_ENTER && event.action == KeyEvent.ACTION_DOWN
            if (action == EditorInfo.IME_ACTION_SEARCH || action == EditorInfo.IME_ACTION_DONE || enter) {
                closeKeyboard()
                // Το Gboard της TV στέλνει «Αναζήτηση» και όταν απλώς βγαίνεις από το πληκτρολόγιο
                // προς τα πάνω: εκεί δεν φεύγουμε, πάμε στο «Δείξε» (ή στις κατηγορίες).
                // Στο κινητό το πλήκτρο αναζήτησης δείχνει αμέσως τα αποτελέσματα.
                when {
                    touch && result?.isEmpty == false -> apply()
                    show.visibility == View.VISIBLE -> show.requestFocus()
                    else -> chips.getChildAt(0)?.requestFocus()
                }
                true
            } else {
                false
            }
        }
        field.addTextChangedListener(object : TextWatcher {
            override fun beforeTextChanged(s: CharSequence?, start: Int, count: Int, after: Int) {}
            override fun onTextChanged(s: CharSequence?, start: Int, before: Int, count: Int) {}
            override fun afterTextChanged(s: Editable?) = update()
        })
        show.setOnClickListener { if (result?.isEmpty == false || isBlank()) apply() }
        reset.setOnClickListener {
            field.setText("")
            genre = ""
            update()
            field.requestFocus()
        }

        buildChips()
        update()
        field.requestFocus()
        if (touch && field.text.isEmpty()) field.post { openKeyboard() }
    }

    // ---------- κατηγορίες ----------

    private fun buildChips() {
        chips.removeAllViews()
        // Η σειρά μένει σταθερή (τα πιο γεμάτα είδη πρώτα): το τηλεχειριστήριο τα βρίσκει πάντα στη θέση τους.
        val genres = LibrarySearch.genres(catalog).map { it.first }
        if (genre.isNotEmpty() && genre !in genres) genre = ""
        chip("")
        genres.forEach { chip(it) }
        val hasGenres = genres.isNotEmpty()
        findViewById<View>(R.id.search_category_label).visibility = if (hasGenres) View.VISIBLE else View.GONE
        chips.visibility = if (hasGenres) View.VISIBLE else View.GONE
    }

    private fun chip(name: String) {
        val view = TextView(this)
        val density = resources.displayMetrics.density
        view.setBackgroundResource(R.drawable.chip_bg)
        @Suppress("DEPRECATION")
        view.setTextColor(resources.getColorStateList(R.color.tab_text))
        view.textSize = if (touch) 15f else 18f
        val h = ((if (touch) 14 else 18) * density).toInt()
        val v = ((if (touch) 7 else 9) * density).toInt()
        view.setPadding(h, v, h, v)
        view.isFocusable = true
        view.isClickable = true
        view.setOnClickListener { pick(name) }
        view.tag = name
        chips.addView(view, ViewGroup.LayoutParams(ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT))
    }

    /** Κείμενο και πλήθος κάθε κατηγορίας για ό,τι έχεις γράψει τώρα («Δράση 0» = εκεί δεν θα βρεις τίποτα). */
    private fun refreshChips() {
        val text = field.text.toString()
        for (i in 0 until chips.childCount) {
            val view = chips.getChildAt(i) as TextView
            val name = view.tag as String
            val selected = name == genre
            val title = name.ifEmpty { getString(R.string.library_category_everything) }
            val shown = if (selected) "✓  $title" else title
            view.isSelected = selected
            if (name.isEmpty()) {
                view.text = shown
                continue
            }
            val n = LibrarySearch.find(catalog, text, name).total
            view.text = SpannableString("$shown  $n").apply {
                // Το πλήθος πιο αχνό: λέει πόσα έχει η κατηγορία χωρίς να φωνάζει.
                setSpan(ForegroundColorSpan(0x99FFFFFF.toInt()), shown.length, length, Spanned.SPAN_EXCLUSIVE_EXCLUSIVE)
            }
            view.alpha = if (n == 0 && !selected) 0.55f else 1f
        }
    }

    private fun pick(name: String) {
        genre = name
        update()
    }

    // ---------- πόσα βρέθηκαν ----------

    private fun isBlank() = field.text.isBlank() && genre.isEmpty()

    private fun update() {
        val found = LibrarySearch.find(catalog, field.text.toString(), genre)
        result = found
        refreshChips()
        reset.visibility = if (isBlank()) View.GONE else View.VISIBLE
        if (found.isEmpty) {
            count.text = getString(R.string.library_search_zero)
            count.setTextColor(color(R.color.text_muted))
            note.text = getString(if (genre.isNotEmpty()) R.string.library_search_zero_hint_genre else R.string.library_search_zero_hint)
            note.visibility = View.VISIBLE
            show.visibility = View.GONE
        } else {
            count.text = describe(found)
            count.setTextColor(color(R.color.accent_light))
            note.visibility = View.GONE
            show.text = if (isBlank()) getString(R.string.library_show_everything)
                else resources.getQuantityString(R.plurals.library_show_n, found.total, found.total)
            show.visibility = View.VISIBLE
        }
        showBackdrop(found.firstBackdrop)
    }

    /** «4 ταινίες και 1 σειρά», «2 ταινίες, 1 σειρά και 3 επεισόδια». */
    private fun describe(found: SearchResult): String {
        val parts = mutableListOf<String>()
        if (found.movies.isNotEmpty()) parts += resources.getQuantityString(R.plurals.library_count_movies, found.movies.size, found.movies.size)
        if (found.series.isNotEmpty()) parts += resources.getQuantityString(R.plurals.library_count_series, found.series.size, found.series.size)
        if (found.episodes.isNotEmpty()) parts += resources.getQuantityString(R.plurals.library_count_episodes, found.episodes.size, found.episodes.size)
        return if (parts.size <= 1) parts.joinToString() else
            parts.dropLast(1).joinToString(", ") + getString(R.string.library_and) + parts.last()
    }

    private fun showBackdrop(url: String?) {
        if (url.isNullOrBlank()) {
            backdrop.animate().alpha(0f).setDuration(200).start()
            backdrop.tag = null
            return
        }
        if (backdrop.tag == url) return
        backdrop.tag = url
        val w = resources.displayMetrics.widthPixels / 2
        ImageLoader.load(backdrop, url, w, w * 9 / 16) { ok ->
            if (ok && backdrop.tag == url) backdrop.animate().alpha(0.32f).setDuration(250).start()
        }
    }

    // ---------- αποτέλεσμα ----------

    private fun apply() {
        closeKeyboard()
        setResult(RESULT_OK, Intent().putExtra(EXTRA_QUERY, field.text.toString().trim()).putExtra(EXTRA_GENRE, genre))
        finish()
    }

    // ---------- πληκτρολόγιο ----------

    private fun openKeyboard() {
        field.requestFocus()
        (getSystemService(Context.INPUT_METHOD_SERVICE) as InputMethodManager).showSoftInput(field, InputMethodManager.SHOW_IMPLICIT)
    }

    private fun closeKeyboard() {
        (getSystemService(Context.INPUT_METHOD_SERVICE) as InputMethodManager).hideSoftInputFromWindow(field.windowToken, 0)
    }

    // ---------- κινητό ----------

    private fun compact() {
        val density = resources.displayMetrics.density
        val pad = (20 * density).toInt()
        findViewById<View>(R.id.search_body).setPadding(pad, (16 * density).toInt(), pad, pad)
        field.layoutParams = (field.layoutParams as LinearLayout.LayoutParams).apply { width = ViewGroup.LayoutParams.MATCH_PARENT }
        field.textSize = 18f
        findViewById<TextView>(R.id.search_title).textSize = 22f
        count.textSize = 28f
        show.textSize = 16f
        reset.textSize = 16f
    }

    private fun tintSearchIcon() {
        field.compoundDrawablesRelative[0]?.mutate()?.setTint(color(R.color.text_muted))
    }

    @Suppress("DEPRECATION")
    private fun color(id: Int) = resources.getColor(id)

    companion object {
        const val EXTRA_QUERY = "query"
        const val EXTRA_GENRE = "genre"
    }
}
