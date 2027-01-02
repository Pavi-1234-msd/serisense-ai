import React, { useState, useEffect } from 'react';
import { useNavigate } from 'react-router-dom';
import { predictLeafDisease, getCurrentRisk } from '../services/api';
import { useLanguage } from '../context/LanguageContext';
import { getLeafDiseaseAdvisory, getConfidenceAssessment, getContextualLeafNotice, LEAF_DISEASE_ADVISORIES } from '../services/leafAdvisories';
import { validateIsLeafImage } from '../utils/imageValidator';
import './LeafDisease.css';

function LeafDisease() {
  const { t, lang } = useLanguage();
  const navigate = useNavigate();
  const [selectedFile, setSelectedFile] = useState(null);
  const [previewUrl, setPreviewUrl] = useState(null);
  const [demo, setDemo] = useState(false);
  useEffect(() => () => {
    if (previewUrl?.startsWith('blob:')) URL.revokeObjectURL(previewUrl);
  }, [previewUrl]);
  const [loading, setLoading] = useState(false);
  const [result, setResult] = useState(null);
  const [error, setError] = useState(null);
  const [dragActive, setDragActive] = useState(false);
  const [invalidImageInfo, setInvalidImageInfo] = useState(null);
  const [farmRisk, setFarmRisk] = useState({ data: null, loading: false, error: null, authError: false });

  // Handle File Selection with Immediate Foliar Validation
  const handleFileChange = async (file) => {
    if (!file) return;
    if (!file.type.startsWith('image/')) {
      setError('Please select a valid image file (JPG, PNG, JPEG).');
      return;
    }
    setError(null);
    setResult(null);
    setDemo(false);
    setSelectedFile(file);
    setPreviewUrl(URL.createObjectURL(file));

    // Immediate validation check
    const valCheck = await validateIsLeafImage(file);
    if (!valCheck.isLeaf) {
      setInvalidImageInfo(valCheck);
    } else {
      setInvalidImageInfo(null);
    }
  };

  // Drag & Drop handlers
  const handleDragOver = (e) => {
    e.preventDefault();
    e.stopPropagation();
    setDragActive(true);
  };

  const handleDragLeave = (e) => {
    e.preventDefault();
    e.stopPropagation();
    setDragActive(false);
  };

  const handleDrop = (e) => {
    e.preventDefault();
    e.stopPropagation();
    setDragActive(false);
    if (e.dataTransfer.files && e.dataTransfer.files[0]) {
      handleFileChange(e.dataTransfer.files[0]);
    }
  };

  // Generate real valid JPEG file for sample buttons so PIL/TensorFlow in Python doesn't crash
  const generateValidJpegFile = (filename, mainColor, spotColor) => {
    return new Promise((resolve) => {
      const canvas = document.createElement('canvas');
      canvas.width = 224;
      canvas.height = 224;
      const ctx = canvas.getContext('2d');
      ctx.fillStyle = mainColor;
      ctx.fillRect(0, 0, 224, 224);
      ctx.fillStyle = spotColor;
      for (let i = 0; i < 20; i++) {
        ctx.beginPath();
        ctx.arc((i * 37) % 220, (i * 53) % 220, 8 + (i % 5) * 3, 0, 2 * Math.PI);
        ctx.fill();
      }
      canvas.toBlob((blob) => {
        const file = new File([blob], filename, { type: 'image/jpeg' });
        resolve(file);
      }, 'image/jpeg', 0.9);
    });
  };

  // Sample leaf selector for fast testing
  const handleSampleSelect = async (sampleName) => {
    setError(null);
    setInvalidImageInfo(null);
    let sampleFile;
    if (sampleName === 'rust') {
      sampleFile = await generateValidJpegFile('mulberry_leaf_rust_sample.jpg', '#388e3c', '#d84315');
    } else if (sampleName === 'spot') {
      sampleFile = await generateValidJpegFile('mulberry_leaf_spot_sample.jpg', '#2e7d32', '#3e2723');
    } else {
      sampleFile = await generateValidJpegFile('mulberry_healthy_leaf.jpg', '#4caf50', '#81c784');
    }
    setDemo(true);
    setPreviewUrl(URL.createObjectURL(sampleFile));
    setSelectedFile(sampleFile);
    setResult(null);
  };

  // Submit for Prediction to REST API
  const handleSubmit = async (e) => {
    e.preventDefault();
    if (!selectedFile && !previewUrl) {
      setError('Please upload or drag a leaf photo first.');
      return;
    }

    setLoading(true);
    setError(null);
    setInvalidImageInfo(null);

    try {
      // Validate image before sending to backend
      if (selectedFile) {
        const valCheck = await validateIsLeafImage(selectedFile);
        if (!valCheck.isLeaf) {
          setInvalidImageInfo(valCheck);
          setLoading(false);
          return;
        }
      }

      const res = await predictLeafDisease(selectedFile, demo);
      if (res.success && res.data) {
        setResult({
          demo: res.data.demo === true,
          imageMissing: res.data.storagePath === null,
          class: res.data.disease,
          confidence: res.data.confidence,
          probabilities: res.data.predictions,
          backendReport: res.data.report || {},
          farmContext: res.data.farm_context || null,
          contextualAdvisory: res.data.contextual_advisory || null
        });

        // Non-blocking query to authenticated GET /api/risk/current for broader farm context
        setFarmRisk({ data: null, loading: true, error: null, authError: false });
        getCurrentRisk()
          .then((riskData) => {
            if (riskData && riskData.success) {
              setFarmRisk({ data: riskData, loading: false, error: null, authError: false });
            } else {
              setFarmRisk({ data: null, loading: false, error: riskData?.message || 'Unavailable', authError: false });
            }
          })
          .catch((riskErr) => {
            const isAuth = riskErr.response?.status === 401 || riskErr.response?.status === 403;
            setFarmRisk({ 
              data: null, 
              loading: false, 
              error: riskErr.message || 'Error', 
              authError: isAuth 
            });
          });
      } else {
        setError(res.message || 'Failed to classify leaf image.');
      }
    } catch (err) {
      if (err.response?.data?.is_invalid) {
        setInvalidImageInfo({
          isLeaf: false,
          reason: err.response.data.message || 'Non-mulberry leaf image detected. Please upload a clear photo of a mulberry leaf.'
        });
      } else {
        setError(err.response?.data?.message || err.message || 'Failed to analyze leaf image. Please verify backend API connectivity.');
      }
    } finally {
      setLoading(false);
    }
  };

  // Build the structured advisory and confidence assessment from backend prediction
  const advisory = result ? getLeafDiseaseAdvisory(result.class, lang) : null;
  const confidenceAssessment = result ? getConfidenceAssessment(result.confidence, lang) : null;
  const contextualNotice = (result && result.contextualAdvisory)
    ? getContextualLeafNotice(result.class, result.contextualAdvisory, lang)
    : null;

  // Concern level badge helper
  const getConcernBadge = (level) => {
    if (level === 'low_concern') {
      return {
        text: t('advisory_low_concern') || 'Low Concern · Healthy Foliage',
        className: 'badge-low-concern'
      };
    } else if (level === 'moderate_concern') {
      return {
        text: t('advisory_moderate_concern') || 'Moderate Concern · Early Intervention',
        className: 'badge-moderate-concern'
      };
    } else {
      return {
        text: t('advisory_requires_attention') || 'Requires Attention · Urgent Field Action',
        className: 'badge-attention'
      };
    }
  };

  // WhatsApp Share Function for Mulberry Leaf Assessment
  const handleWhatsAppShare = () => {
    if (!result || !advisory) return;

    const chemicalInfo = result.backendReport?.chemical_control
      ? (typeof result.backendReport.chemical_control === 'object'
          ? `${result.backendReport.chemical_control.name || 'Recommended fungicide'} (${result.backendReport.chemical_control.dosage || 'Standard dosage'})`
          : result.backendReport.chemical_control)
      : (advisory.management?.[0] || 'Observe sanitary field measures');

    const message =
`🌿 *SeriSense AI — Mulberry Leaf Assessment Report*
━━━━━━━━━━━━━━━━━━━━━━
📋 *Assessment:* ${advisory.title || result.class}
📊 *Confidence:* ${result.confidence}%
⚠️ *Advisory Level:* ${getConcernBadge(advisory.severityLevel).text}
━━━━━━━━━━━━━━━━━━━━━━
🔍 *Observation:*
${advisory.shortExplanation || 'Foliar pathology analysis'}

🐛 *Silkworm Feeding Safety:*
${advisory.silkwormSafety === 'safe' ? t('safe_to_feed') : '🛑 UNSAFE FOR FEEDING — High risk to silkworm health'}
${result.backendReport?.silkworm_impact ? `(${result.backendReport.silkworm_impact})` : ''}

📌 *Immediate Field Actions:*
${Array.isArray(advisory.immediateActions)
  ? advisory.immediateActions.slice(0, 3).map((a, i) => `${i + 1}. ${a}`).join('\n')
  : 'See app for complete protocol'}

🌱 *Recommended Treatment:*
${chemicalInfo}

🛡️ *What NOT to Do:*
${Array.isArray(advisory.avoid)
  ? advisory.avoid.slice(0, 2).map((av, i) => `✕ ${av}`).join('\n')
  : 'Follow sericultural SOP'}
━━━━━━━━━━━━━━━━━━━━━━
🤖 _Generated by SeriSense AI_
_AI-Powered Sericulture Advisory_
_Sri Krishna College of Technology_`;

    const whatsappUrl = `https://wa.me/?text=${encodeURIComponent(message)}`;
    window.open(whatsappUrl, '_blank');
  };

  return (
    <div className="leaf-disease-container">
      {/* Header */}
      <div className="page-header">
        <div className="header-icon">🌿</div>
        <div>
          <h1 className="header-title">{t('leaf_title') || 'Mulberry Leaf Disease Detection'}</h1>
          <p className="header-subtitle">{t('leaf_subtitle') || 'AI-assisted crop protection and decision-support system for sericulture farmers'}</p>
        </div>
        <div className="header-badge">
          <span className="badge-chip">MobileNetV2 CNN</span>
        </div>
      </div>

      <div className="content-grid">
        {/* Left Column: Upload Box */}
        <div className="upload-card">
          <h3 className="card-title">{t('upload_title') || '1. Upload Leaf Photo'}</h3>
          <p className="card-desc">{t('upload_desc') || 'Select a leaf photo from your gallery or use camera input'}</p>

          <form onSubmit={handleSubmit}>
            <div
              className={`dropzone ${dragActive ? 'drag-active' : ''} ${previewUrl ? 'has-preview' : ''}`}
              onDragOver={handleDragOver}
              onDragLeave={handleDragLeave}
              onDrop={handleDrop}
            >
              <input
                type="file"
                id="leafFileInput"
                accept="image/*"
                onChange={(e) => handleFileChange(e.target.files[0])}
                style={{ display: 'none' }}
              />

              {previewUrl ? (
                <div className="preview-wrapper">
                  <img src={previewUrl} alt="Leaf Preview" className="preview-image" />
                  <div className="preview-overlay">
                    <button
                      type="button"
                      className="btn-change"
                      onClick={() => document.getElementById('leafFileInput').click()}
                    >
                      {t('btn_change_photo') || '📷 Retake / Change'}
                    </button>
                  </div>
                </div>
              ) : (
                <div
                  className="dropzone-content"
                  onClick={() => document.getElementById('leafFileInput').click()}
                >
                  <div className="dropzone-icon">📸</div>
                  <p className="dropzone-prompt">{t('dropzone_prompt') || 'Click to upload or drag leaf image here'}</p>
                  <span className="dropzone-hint">Supports JPG, PNG, JPEG</span>
                </div>
              )}
            </div>

            {/* Quick Sample Selector */}
            <div className="sample-selector">
              <span className="sample-label">{t('sample_label') || 'Quick Test Samples:'}</span>
              <div className="sample-buttons">
                <button
                  type="button"
                  className="sample-btn rust"
                  onClick={() => handleSampleSelect('rust')}
                >
                  {t('sample_rust') || '🍂 Leaf Rust'}
                </button>
                <button
                  type="button"
                  className="sample-btn spot"
                  onClick={() => handleSampleSelect('spot')}
                >
                  {t('sample_spot') || '🟤 Leaf Spot'}
                </button>
                <button
                  type="button"
                  className="sample-btn healthy"
                  onClick={() => handleSampleSelect('healthy')}
                >
                  {t('sample_healthy') || '🍃 Healthy Leaf'}
                </button>
              </div>
            </div>

            {result?.demo && <p role="status">{t('sample_notice')}</p>}
            {result?.imageMissing && <p role="status">{t('image_missing')}</p>}
            {error && <div className="error-alert">⚠️ {error}</div>}

            {invalidImageInfo && (
              <div className="error-alert" style={{ background: '#fff3cd', color: '#856404', borderColor: '#ffeeba' }}>
                ⚠️ <strong>Non-Leaf Image:</strong> {invalidImageInfo.reason}
              </div>
            )}

            <button
              type="submit"
              className="btn-submit"
              disabled={loading || (!selectedFile && !previewUrl) || Boolean(invalidImageInfo)}
              style={invalidImageInfo ? { opacity: 0.6, cursor: 'not-allowed' } : {}}
            >
              {loading ? (
                <>
                  <span className="spinner"></span> {t('analyzing_leaf') || 'Analyzing Leaf with AI...'}
                </>
              ) : invalidImageInfo ? (
                '🚫 Please Upload a Valid Mulberry Leaf'
              ) : (
                t('btn_run_ai') || '🔬 Analyze Leaf with AI'
              )}
            </button>
          </form>
        </div>

        {/* Right Column: Prediction Results & Decision Support */}
        <div className="result-card">
          {/* Invalid Image Fallback */}
          {invalidImageInfo && !loading && (
            <div className="invalid-image-card">
              <div className="invalid-icon">⚠️</div>
              <h3 className="invalid-title">{t('invalid_image_title') || 'Not a Mulberry Leaf / Invalid Image'}</h3>
              <p className="invalid-desc">{invalidImageInfo.reason || (t('invalid_image_desc') || 'The uploaded photo does not appear to contain a clear mulberry leaf.')}</p>
              <div className="invalid-tips">
                <h4>{t('invalid_image_tips_header') || '💡 Tips for Accurate AI Assessment:'}</h4>
                <ul>
                  <li>✓ {t('invalid_image_tip_1') || 'Ensure the photo shows a clear, close-up mulberry leaf.'}</li>
                  <li>✓ {t('invalid_image_tip_2') || 'Avoid uploading screenshots, charts, documents, or unrelated objects.'}</li>
                  <li>✓ {t('invalid_image_tip_3') || 'Take photos under bright, natural daylight with leaf filling the frame.'}</li>
                </ul>
              </div>
              <button
                type="button"
                className="btn-retry"
                onClick={() => document.getElementById('leafFileInput').click()}
              >
                📷 {t('btn_change_photo') || 'Upload Another Photo'}
              </button>
            </div>
          )}

          {/* Empty State */}
          {!result && !loading && !invalidImageInfo && (
            <div className="empty-state">
              <div className="empty-icon">🔬</div>
              <h3>{t('no_prediction') || 'AI Decision Support Ready'}</h3>
              <p>{t('no_prediction_desc') || 'Upload a clear photograph of a mulberry leaf to run instant classification and receive structured field recommendations.'}</p>
            </div>
          )}

          {/* Loading State */}
          {loading && (
            <div className="loading-state">
              <div className="loading-spinner"></div>
              <h3>{t('analyzing_leaf') || 'Analyzing Mulberry Leaf...'}</h3>
              <p>{t('analyzing_sub') || 'Extracting deep feature vectors through MobileNetV2 CNN layers'}</p>
            </div>
          )}

          {/* Structured Contextual Decision-Support Report */}
          {result && advisory && !loading && (
            <div className="prediction-report decision-support-report">
              {/* Farm-Specific Assessment Callout (Attaches contextual farm-state advisory at moment of prediction) */}
              {contextualNotice && (
                <div className={`farm-specific-callout risk-${contextualNotice.riskLevel.toLowerCase()}`}>
                  <div className="callout-header">
                    <span className="callout-badge-icon">🌾</span>
                    <div className="callout-title-wrap">
                      <span className="callout-badge">{contextualNotice.tag}</span>
                      {contextualNotice.rearingStage && (
                        <span className="callout-stage-tag">🐛 {contextualNotice.rearingStage}</span>
                      )}
                    </div>
                    <span className={`callout-risk-pill level-${contextualNotice.riskLevel.toLowerCase()}`}>
                      {contextualNotice.riskLevel}
                    </span>
                  </div>

                  <p className="callout-primary-msg">
                    {contextualNotice.primaryMessage}
                  </p>

                  {contextualNotice.contextualNotes.length > 0 && (
                    <div className="callout-notes-list">
                      {contextualNotice.contextualNotes.map((note, idx) => (
                        <div key={idx} className="callout-note-item">
                          <span className="note-icon">⚠️</span>
                          <span>{note}</span>
                        </div>
                      ))}
                    </div>
                  )}

                  {contextualNotice.factors.length > 0 && (
                    <div className="callout-factors-row">
                      <span className="factors-label">Contributing Factors:</span>
                      <span className="factors-tags">
                        {contextualNotice.factors.join(' · ')}
                      </span>
                    </div>
                  )}
                </div>
              )}

              {/* SECTION 1: AI LEAF ASSESSMENT */}
              <div className="advisory-card section-card-ai-assessment">
                <div className="section-card-header">
                  <div className="badge-tag-wrap">
                    <span className="badge-assessment-tag">
                      {t('section_ai_assessment') || '1. AI Leaf Assessment'}
                    </span>
                    <span className="text-preliminary-disclaimer">
                      ℹ️ {t('preliminary_assessment_notice') || 'AI-based preliminary assessment · Not a certified laboratory diagnosis'}
                    </span>
                  </div>
                </div>

                {/* Uploaded Leaf Image Preview + Assessment Summary */}
                <div className="assessment-media-summary-grid">
                  {previewUrl && (
                    <div className="assessment-image-preview-wrap">
                      <img src={previewUrl} alt="Assessed Mulberry Leaf" className="assessment-leaf-img" />
                      <span className="img-caption-tag">Assessed Foliar Sample</span>
                    </div>
                  )}

                  <div className="assessment-classification-panel">
                    <div className={`report-header ${advisory.severityLevel === 'low_concern' ? 'status-healthy' : 'status-diseased'}`}>
                      <div className="result-main">
                        <span className="result-label">{advisory.statusHuman}</span>
                        <h2 className="result-disease">{advisory.title}</h2>
                      </div>
                      <div className="result-confidence">
                        <span className="conf-value">{result.confidence}%</span>
                        <span className="conf-label">{t('confidence') || 'Confidence'}</span>
                      </div>
                    </div>

                    <div className="assessment-meta-row">
                      <div className="meta-item">
                        <span className="meta-item-label">{t('advisory_concern_label') || 'Advisory Risk Level'}</span>
                        <span className={`meta-concern-badge ${getConcernBadge(advisory.severityLevel).className}`}>
                          {getConcernBadge(advisory.severityLevel).text}
                        </span>
                      </div>
                      <div className="meta-item">
                        <span className="meta-item-label">{t('confidence') || 'Confidence Level'}</span>
                        <span className={`meta-conf-badge conf-${confidenceAssessment.level}`}>
                          {confidenceAssessment.label}
                        </span>
                      </div>
                    </div>

                    {confidenceAssessment.isLow && (
                      <div className="low-confidence-alert">
                        <span className="alert-icon">⚠️</span>
                        <div className="alert-body">
                          <strong>{confidenceAssessment.label}</strong>
                          <p>{confidenceAssessment.lowAdvice}</p>
                        </div>
                      </div>
                    )}
                  </div>
                </div>

                {/* Complete 3-Class Prediction Distribution */}
                {result.probabilities && Object.keys(result.probabilities).length > 0 && (
                  <div className="prediction-distribution-card">
                    <div className="distribution-header">
                      <span className="distribution-icon">📊</span>
                      <div>
                        <h4 className="distribution-title">
                          {t('prediction_distribution_title') || 'Model Prediction Distribution'}
                        </h4>
                        <p className="distribution-subtitle">
                          {t('prediction_distribution_subtitle') || 'Exact model output confidence across all three target leaf classes (not disease outbreak probability)'}
                        </p>
                      </div>
                    </div>

                    <div className="distribution-list">
                      {['Disease Free leaves', 'Leaf Rust', 'Leaf Spot'].map((clsKey) => {
                        const rawPct = result.probabilities[clsKey];
                        if (rawPct === undefined || rawPct === null) return null;
                        const isTopClass = clsKey.toLowerCase().trim() === result.class?.toLowerCase().trim();
                        const displayPct = typeof rawPct === 'number' ? rawPct.toFixed(2) : parseFloat(rawPct || 0).toFixed(2);
                        const barWidth = Math.min(100, Math.max(0, parseFloat(displayPct)));
                        const classAdvisory = LEAF_DISEASE_ADVISORIES[clsKey]?.[lang] || LEAF_DISEASE_ADVISORIES[clsKey]?.en;
                        const classDisplayName = classAdvisory?.title || clsKey;

                        return (
                          <div key={clsKey} className={`distribution-row ${isTopClass ? 'is-top-prediction' : ''}`}>
                            <div className="dist-row-label">
                              <div className="dist-name-wrap">
                                <span className="dist-name">{classDisplayName}</span>
                                {isTopClass && (
                                  <span className="top-class-badge">
                                    ★ {t('top_prediction_tag') || 'Top Assessed Class'}
                                  </span>
                                )}
                              </div>
                              <span className="dist-pct-num">{displayPct}%</span>
                            </div>
                            <div className="dist-track">
                              <div
                                className={`dist-fill ${isTopClass ? 'dist-fill-top' : 'dist-fill-secondary'}`}
                                style={{ width: `${barWidth}%` }}
                              ></div>
                            </div>
                          </div>
                        );
                      })}
                    </div>
                  </div>
                )}
              </div>

              {/* SECTION 2: WHAT THIS RESULT MEANS */}
              <div className="advisory-card section-card-meaning">
                <div className="section-card-header">
                  <span className="section-icon">💡</span>
                  <h3 className="section-title">{t('section_meaning') || '2. What This Result Means'}</h3>
                </div>
                <div className="explanation-card-content">
                  <p className="explanation-text-primary">
                    {result.contextualAdvisory?.assessment_summary || (
                      result.class === 'Disease Free leaves'
                        ? 'The uploaded leaf shows visual characteristics that are more consistent with Disease Free leaves than the other supported classes. Intact leaf lamina and absence of rust pustules or circular necrotic lesions.'
                        : `The uploaded leaf shows visual characteristics that are more consistent with ${result.class} than the other supported classes.`
                    )}
                  </p>
                  <p className="explanation-text-secondary">
                    {advisory.shortExplanation}
                  </p>
                </div>
              </div>

              {/* SECTION 3: CURRENT FARM CONTEXT */}
              <div className="advisory-card section-card-farm-context">
                <div className="section-card-header">
                  <span className="section-icon">🌾</span>
                  <div>
                    <h3 className="section-title">{t('section_farm_context') || '3. Current Farm Context'}</h3>
                    <p className="section-subtitle">Authenticated farm environmental & rearing observations from cloud records</p>
                  </div>
                </div>

                <div className="farm-context-grid">
                  <div className="context-item-box">
                    <span className="context-item-icon">🐛</span>
                    <div className="context-item-body">
                      <span className="context-label">{t('label_rearing_stage') || 'Silkworm Rearing Stage'}</span>
                      <span className="context-value">
                        {result.farmContext?.stage && result.farmContext.stage !== 'Not available'
                          ? result.farmContext.stage
                          : (farmRisk.data?.stage || t('val_not_available') || 'Not available')}
                      </span>
                    </div>
                  </div>

                  <div className="context-item-box">
                    <span className="context-item-icon">🌡️</span>
                    <div className="context-item-body">
                      <span className="context-label">{t('label_climate_status') || 'Latest Climate Status'}</span>
                      <span className="context-value">
                        {result.farmContext?.climate_status && result.farmContext.climate_status !== 'Not available'
                          ? result.farmContext.climate_status
                          : (farmRisk.data?.climate_status || t('val_not_available') || 'Not available')}
                        {result.farmContext?.climate_temperature ? ` (${result.farmContext.climate_temperature}°C, ${result.farmContext.climate_humidity}%)` : ''}
                      </span>
                    </div>
                  </div>

                  <div className="context-item-box">
                    <span className="context-item-icon">🩺</span>
                    <div className="context-item-body">
                      <span className="context-label">{t('label_silkworm_status') || 'Latest Silkworm Assessment'}</span>
                      <span className="context-value">
                        {result.farmContext?.latest_silkworm_assessment && result.farmContext.latest_silkworm_assessment !== 'No recent assessment recorded'
                          ? result.farmContext.latest_silkworm_assessment
                          : (t('val_no_recent_assessment') || 'No recent assessment recorded')}
                      </span>
                    </div>
                  </div>

                  <div className="context-item-box">
                    <span className="context-item-icon">🌿</span>
                    <div className="context-item-body">
                      <span className="context-label">{t('label_recent_leaf_activity') || 'Recent Leaf Activity'}</span>
                      <span className="context-value">
                        {result.farmContext?.recent_leaf_activity && result.farmContext.recent_leaf_activity !== 'No prior leaf records found'
                          ? result.farmContext.recent_leaf_activity
                          : (t('val_no_leaf_records') || 'No prior leaf records found')}
                      </span>
                    </div>
                  </div>
                </div>
              </div>

              {/* SECTION 4: PRIORITY ACTION PLAN */}
              <div className="advisory-card section-card-priority-plan">
                <div className="section-card-header">
                  <span className="section-icon">📋</span>
                  <div>
                    <h3 className="section-title">{t('section_priority_plan') || '4. Priority Action Plan'}</h3>
                    <p className="section-subtitle">Structured operational guidance partitioned by urgency and operational phase</p>
                  </div>
                </div>

                <div className="action-plan-categories-grid">
                  {/* Category 1: Immediate Check */}
                  {Array.isArray(advisory.immediateActions) && advisory.immediateActions.length > 0 && (
                    <div className="action-category-card cat-immediate">
                      <div className="cat-card-header">
                        <span className="cat-icon">⚡</span>
                        <h4>{t('cat_immediate_check') || 'Immediate Check'}</h4>
                      </div>
                      <ul className="cat-action-list">
                        {advisory.immediateActions.map((action, idx) => (
                          <li key={idx}>
                            <span className="action-bullet">•</span>
                            <span>{action}</span>
                          </li>
                        ))}
                      </ul>
                    </div>
                  )}

                  {/* Category 2: Farm Management */}
                  {Array.isArray(advisory.management) && advisory.management.length > 0 && (
                    <div className="action-category-card cat-management">
                      <div className="cat-card-header">
                        <span className="cat-icon">🌱</span>
                        <h4>{t('cat_farm_management') || 'Farm Management'}</h4>
                      </div>
                      <ul className="cat-action-list">
                        {advisory.management.map((item, idx) => (
                          <li key={idx}>
                            <span className="action-bullet">•</span>
                            <span>{item}</span>
                          </li>
                        ))}
                      </ul>
                    </div>
                  )}

                  {/* Category 3: Monitor */}
                  {Array.isArray(advisory.monitoring) && advisory.monitoring.length > 0 && (
                    <div className="action-category-card cat-monitor">
                      <div className="cat-card-header">
                        <span className="cat-icon">🔍</span>
                        <h4>{t('cat_monitor') || 'Monitor'}</h4>
                      </div>
                      <ul className="cat-action-list">
                        {advisory.monitoring.map((item, idx) => (
                          <li key={idx}>
                            <span className="action-bullet">•</span>
                            <span>{item}</span>
                          </li>
                        ))}
                      </ul>
                    </div>
                  )}

                  {/* Category 4: Verify / Escalate */}
                  {advisory.expertHelp && (
                    <div className="action-category-card cat-verify">
                      <div className="cat-card-header">
                        <span className="cat-icon">👨‍🌾</span>
                        <h4>{t('cat_verify_escalate') || 'Verify / Escalate'}</h4>
                      </div>
                      <p className="cat-verify-text">
                        {advisory.expertHelp}
                      </p>
                    </div>
                  )}
                </div>

                {/* Silkworm Batch Safety Card */}
                <div className={`silkworm-safety-card ${advisory.silkwormSafety === 'safe' ? 'safety-safe' : 'safety-unsafe'}`}>
                  <div className="safety-card-header">
                    <span className="safety-icon">{advisory.silkwormSafety === 'safe' ? '✅' : '🛑'}</span>
                    <h4>{t('section_silkworm_safety_title') || 'Silkworm Batch Feeding Safety'}</h4>
                  </div>
                  <p className="safety-summary">
                    {advisory.silkwormSafety === 'safe'
                      ? (t('safe_to_feed') || 'A photo alone cannot confirm feeding safety. Check the leaves and any recent treatments before use.')
                      : (t('unsafe_to_feed') || 'UNSAFE FOR FEEDING: High risk of silkworm nutritional distress, digestive disorder, and cocoon quality loss.')}
                  </p>
                  {result.backendReport?.silkworm_impact && (
                    <p className="safety-details">{result.backendReport.silkworm_impact}</p>
                  )}
                </div>

                {/* Chemical Safety Disclaimer */}
                <div className="chemical-safety-disclaimer-box">
                  <div className="disclaimer-title-row">
                    <span className="disclaimer-icon">⚠️</span>
                    <strong>{t('chem_safety_disclaimer_title') || 'Chemical Safety & Decision-Support Notice'}</strong>
                  </div>
                  <p className="disclaimer-text">
                    {t('chem_safety_disclaimer_text') || 'Fungicide information is provided as decision support and not a chemical prescription. Product use must strictly follow the official product label, local Central Silk Board / Department of Sericulture recommendations, and verified safe feeding waiting intervals.'}
                  </p>
                </div>
              </div>

              {/* SECTION 5: WHAT TO MONITOR */}
              <div className="advisory-card section-card-monitoring">
                <div className="section-card-header">
                  <span className="section-icon">☑️</span>
                  <div>
                    <h3 className="section-title">{t('section_monitoring_checklist') || '5. What to Monitor'}</h3>
                    <p className="section-subtitle">Recommended field verification steps derived from verified agricultural knowledge</p>
                  </div>
                </div>

                <div className="monitoring-checklist-container">
                  {[
                    "Inspect nearby leaves across the plot for similar visible foliar symptoms",
                    "Observe whether similar symptoms appear on newly emerging shoots or adjacent rows",
                    "Reassess foliar health if yellowing, rust pustules, or dark spots persist after 48-72 hours",
                    "Record another assessment in SeriSense AI when ambient weather or foliar conditions shift"
                  ].map((checkItem, idx) => (
                    <label key={idx} className="checklist-item-row">
                      <input type="checkbox" className="checklist-checkbox" defaultChecked={idx === 0} />
                      <span className="checklist-item-text">{checkItem}</span>
                    </label>
                  ))}
                </div>
              </div>

              {/* SECTION 6: FARM RISK CONTEXT (SericultureRiskEngine Integration) */}
              <div className="advisory-card section-card-farm-risk">
                <div className="section-card-header">
                  <span className="section-icon">🌐</span>
                  <div>
                    <h3 className="section-title">{t('section_farm_risk') || '6. Farm Risk Context'}</h3>
                    <p className="section-subtitle">{t('farm_risk_context_subtitle') || 'Integrated sericulture decision-support context evaluated by Risk Engine'}</p>
                  </div>
                </div>

                <div className="leaf-farm-risk-container">
                  {farmRisk.loading && (
                    <div className="farm-risk-loading-card">
                      <span className="spinner-inline"></span>
                      <p>{t('farm_risk_loading') || 'Loading farm risk context from Risk Engine...'}</p>
                    </div>
                  )}

                  {farmRisk.error && !farmRisk.loading && (
                    <div className="farm-risk-notice-card warning-notice">
                      <span className="notice-icon">🌐</span>
                      <div className="notice-text">
                        <strong>{t('farm_risk_context_title') || 'Current Farm Risk Context'}</strong>
                        <p>
                          {farmRisk.authError
                            ? (t('farm_risk_auth_notice') || 'Please sign in to view integrated farm risk context.')
                            : (t('farm_risk_unavailable') || 'Farm risk context is temporarily unavailable. The leaf assessment result remains valid.')}
                        </p>
                      </div>
                    </div>
                  )}

                  {farmRisk.data && !farmRisk.loading && farmRisk.data.status === 'INSUFFICIENT_DATA' && (
                    <div className="farm-risk-notice-card insufficient-notice">
                      <div className="notice-header">
                        <span className="notice-icon">📋</span>
                        <h4 className="notice-title">{t('farm_risk_context_title') || 'Current Farm Risk Context'}</h4>
                      </div>
                      <div className="notice-body">
                        <p className="insufficient-heading">
                          <strong>{t('insufficient_risk_title') || 'Insufficient farm data for an integrated risk assessment.'}</strong>
                        </p>
                        <p className="insufficient-detail">
                          {farmRisk.data.explanation || (t('insufficient_risk_advice') || 'Complete a climate check or silkworm assessment to build broader farm context.')}
                        </p>
                      </div>
                    </div>
                  )}

                  {farmRisk.data && !farmRisk.loading && farmRisk.data.status === 'EVALUATED' && (
                    <div className="farm-risk-context-card">
                      <div className="risk-metrics-row">
                        <div className="risk-metric-box">
                          <span className="metric-title">{t('risk_level_label') || 'Risk Level'}</span>
                          <span className={`risk-level-badge level-${(farmRisk.data.risk_level || '').toLowerCase()}`}>
                            {farmRisk.data.risk_level}
                          </span>
                        </div>
                        <div className="risk-metric-box">
                          <span className="metric-title">{t('priority_index_label') || 'Priority Index'}</span>
                          <div className="metric-score-wrap">
                            <span className="metric-score-value">{farmRisk.data.risk_score}</span>
                            <span className="metric-score-denom">/ 100</span>
                          </div>
                          <span className="metric-not-prob">
                            Decision-Support Priority Index — Not a probability
                          </span>
                        </div>
                      </div>

                      {farmRisk.data.explanation && (
                        <p className="risk-explanation-text">{farmRisk.data.explanation}</p>
                      )}

                      {Array.isArray(farmRisk.data.factors) && farmRisk.data.factors.length > 0 && (
                        <div className="risk-factors-wrap">
                          <span className="factors-title">Contributing Farm Factors:</span>
                          <ul className="risk-factors-list">
                            {farmRisk.data.factors.map((factor, idx) => (
                              <li key={idx}>• {factor}</li>
                            ))}
                          </ul>
                        </div>
                      )}

                      {Array.isArray(farmRisk.data.priority_actions) && farmRisk.data.priority_actions.length > 0 && (
                        <div className="risk-priority-actions-wrap">
                          <span className="factors-title">Engine Priority Actions:</span>
                          <ul className="risk-factors-list">
                            {farmRisk.data.priority_actions.map((act, idx) => (
                              <li key={idx}>⚡ {act}</li>
                            ))}
                          </ul>
                        </div>
                      )}

                      <div className="risk-context-disclaimer">
                        {t('broader_context_disclaimer') || 'ℹ️ Farm risk context reflects recent ambient, foliar, and rearing records across your farm. It provides holistic decision support and does not alter this individual leaf model prediction.'}
                      </div>
                    </div>
                  )}
                </div>
              </div>

              {/* SECTION 7: EXPERT VERIFICATION */}
              <div className="advisory-card section-card-expert-verification">
                <div className="section-card-header">
                  <span className="section-icon">🏛️</span>
                  <h3 className="section-title">{t('section_expert_verification') || '7. Expert Verification'}</h3>
                </div>
                <div className="expert-verification-body">
                  <p className="expert-verification-notice">
                    {t('expert_verification_text') || 'This assessment is based on image classification and available farm records. It does not replace laboratory or field-expert confirmation. Consider verification by a local sericulture/agriculture extension officer if symptoms persist or spread.'}
                  </p>
                </div>
              </div>

              {/* WhatsApp Share Button */}
              <div className="whatsapp-share-bar" style={{ margin: '14px 0 10px' }}>
                <button
                  type="button"
                  onClick={handleWhatsAppShare}
                  style={{
                    width: '100%',
                    padding: '12px 18px',
                    borderRadius: '12px',
                    fontWeight: '700',
                    fontSize: '0.98rem',
                    border: 'none',
                    cursor: 'pointer',
                    background: 'linear-gradient(135deg, #25D366, #128C7E)',
                    color: '#ffffff',
                    boxShadow: '0 4px 14px rgba(37, 211, 102, 0.3)',
                    display: 'flex',
                    alignItems: 'center',
                    justifyContent: 'center',
                    gap: '10px',
                    transition: 'all 0.2s ease'
                  }}
                  onMouseOver={e => {
                    e.currentTarget.style.transform = 'translateY(-2px)';
                    e.currentTarget.style.boxShadow = '0 6px 18px rgba(37, 211, 102, 0.4)';
                  }}
                  onMouseOut={e => {
                    e.currentTarget.style.transform = 'translateY(0)';
                    e.currentTarget.style.boxShadow = '0 4px 14px rgba(37, 211, 102, 0.3)';
                  }}
                >
                  <span style={{ fontSize: '1.2rem' }}>📲</span>
                  {t('btn_share_whatsapp') || 'Share Assessment Report on WhatsApp'}
                </button>
              </div>

              {/* History Confirmation & Navigation */}
              <div className="history-link-footer">
                <span className="history-saved-indicator">
                  ✅ Saved to Cloud Firestore History
                </span>
                <button
                  type="button"
                  className="btn-history-nav"
                  onClick={() => navigate('/history?tab=leaf')}
                >
                  {t('btn_view_history_log') || '📜 View Scan in History'}
                </button>
              </div>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}

export default LeafDisease;
